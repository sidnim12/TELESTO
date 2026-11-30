"""Threshold-based deviation detection for fermentation batch comparisons.

This module identifies trajectory deviations from a reference batch.
It does not infer biological causes, establish process safety, or recommend
process interventions.

Thresholds and minimum durations must be explicitly supplied for each
variable. They are not universal fermentation limits.
"""

from dataclasses import dataclass
import math
from typing import Literal, Mapping

from .batch_comparison import BatchComparison


DeviationDirection = Literal[
    "both",
    "positive",
    "negative",
]


class DeviationDetectionError(ValueError):
    """Raised when deviation detection inputs are invalid."""


@dataclass(frozen=True)
class DeviationRule:
    """User-configured deviation threshold for one process variable.

    absolute_threshold:
        Minimum absolute deviation required to trigger an event.
        Must use the same unit as the compared variable.

    minimum_duration_h:
        Minimum continuous exceedance duration required for an event.

    direction:
        "positive" detects current values above the reference.
        "negative" detects current values below the reference.
        "both" detects either direction.
    """

    absolute_threshold: float
    minimum_duration_h: float
    direction: DeviationDirection = "both"


@dataclass(frozen=True)
class DeviationEvent:
    """One continuous threshold-exceedance episode."""

    variable: str
    unit: str
    direction: Literal["positive", "negative"]

    threshold: float

    start_time_h: float
    end_time_h: float
    duration_h: float

    start_deviation: float
    end_deviation: float

    peak_deviation: float
    peak_absolute_deviation: float

    supporting_intervals: int


@dataclass(frozen=True)
class DeviationWarning:
    """A limitation encountered during deviation detection."""

    code: str
    message: str
    variable: str | None = None


@dataclass(frozen=True)
class DeviationDetectionResult:
    """Deviation events found in a batch comparison."""

    reference_batch_id: str
    current_batch_id: str

    analyzed_variables: tuple[str, ...]
    events: tuple[DeviationEvent, ...]
    warnings: tuple[DeviationWarning, ...]


@dataclass
class _EpisodeBuilder:
    """Mutable internal representation used while joining event segments."""

    start_time_h: float
    end_time_h: float

    start_deviation: float
    end_deviation: float

    peak_deviation: float
    supporting_intervals: int


def _validate_rule(
    variable: str,
    rule: DeviationRule,
) -> None:
    """Validate one explicitly configured deviation rule."""

    if not isinstance(rule, DeviationRule):
        raise DeviationDetectionError(
            f"The rule for {variable!r} must be a DeviationRule."
        )

    threshold = rule.absolute_threshold
    minimum_duration = rule.minimum_duration_h

    if (
        not math.isfinite(threshold)
        or threshold <= 0
    ):
        raise DeviationDetectionError(
            f"The absolute threshold for {variable!r} "
            "must be a finite positive number."
        )

    if (
        not math.isfinite(minimum_duration)
        or minimum_duration < 0
    ):
        raise DeviationDetectionError(
            f"The minimum duration for {variable!r} "
            "must be finite and non-negative."
        )

    if rule.direction not in (
        "both",
        "positive",
        "negative",
    ):
        raise DeviationDetectionError(
            f"Invalid direction {rule.direction!r} for {variable!r}. "
            "Use 'both', 'positive', or 'negative'."
        )


def _validate_variable_comparison(
    comparison,
    variable: str,
    overlap_start_h: float,
    overlap_end_h: float,
) -> dict[float, float]:
    """Validate aligned deviation values and supported intervals."""

    if not (
        len(comparison.time_h)
        == len(comparison.deviations)
    ):
        raise DeviationDetectionError(
            f"{variable!r} has inconsistent time and deviation lengths."
        )

    if len(comparison.time_h) < 2:
        raise DeviationDetectionError(
            f"{variable!r} has insufficient aligned observations."
        )

    if any(
        not math.isfinite(float(time_h))
        for time_h in comparison.time_h
    ):
        raise DeviationDetectionError(
            f"{variable!r} contains non-finite timestamps."
        )

    if any(
        not math.isfinite(float(value))
        for value in comparison.deviations
    ):
        raise DeviationDetectionError(
            f"{variable!r} contains non-finite deviations."
        )

    if any(
        right <= left
        for left, right in zip(
            comparison.time_h,
            comparison.time_h[1:],
        )
    ):
        raise DeviationDetectionError(
            f"{variable!r} timestamps must be strictly increasing."
        )

    deviation_by_time = {
        float(time_h): float(deviation)
        for time_h, deviation in zip(
            comparison.time_h,
            comparison.deviations,
            strict=True,
        )
    }

    if not comparison.valid_intervals:
        raise DeviationDetectionError(
            f"{variable!r} contains no valid comparison intervals."
        )

    previous_end: float | None = None
    tolerance = 1e-9

    for interval in comparison.valid_intervals:

        if len(interval) != 2:
            raise DeviationDetectionError(
                f"{variable!r} contains an invalid interval."
            )

        start_time_h = float(interval[0])
        end_time_h = float(interval[1])

        if (
            not math.isfinite(start_time_h)
            or not math.isfinite(end_time_h)
        ):
            raise DeviationDetectionError(
                f"{variable!r} contains a non-finite interval."
            )

        if start_time_h >= end_time_h:
            raise DeviationDetectionError(
                f"{variable!r} contains a non-positive interval."
            )

        if (
            start_time_h < overlap_start_h - tolerance
            or end_time_h > overlap_end_h + tolerance
        ):
            raise DeviationDetectionError(
                f"{variable!r} contains an interval outside "
                "the shared batch comparison window."
            )

        if (
            previous_end is not None
            and start_time_h < previous_end - tolerance
        ):
            raise DeviationDetectionError(
                f"{variable!r} valid intervals overlap or are unordered."
            )

        if (
            start_time_h not in deviation_by_time
            or end_time_h not in deviation_by_time
        ):
            raise DeviationDetectionError(
                f"{variable!r} valid interval endpoints are missing "
                "from the aligned deviation data."
            )

        previous_end = end_time_h

    return deviation_by_time


def _threshold_segment(
    start_time_h: float,
    end_time_h: float,
    start_deviation: float,
    end_deviation: float,
    threshold: float,
    direction: Literal["positive", "negative"],
) -> tuple[float, float, float, float, float] | None:
    """Find the part of one linear segment exceeding a threshold.

    Returns:
        start time,
        end time,
        deviation at event start,
        deviation at event end,
        peak signed deviation.

    The threshold crossing is estimated by linear interpolation.
    """

    if direction == "positive":
        scaled_start = start_deviation
        scaled_end = end_deviation
    else:
        scaled_start = -start_deviation
        scaled_end = -end_deviation

    start_excess = scaled_start - threshold
    end_excess = scaled_end - threshold

    # Neither endpoint is above the threshold.
    if start_excess <= 0 and end_excess <= 0:
        return None

    # The complete interval exceeds the threshold.
    if start_excess > 0 and end_excess > 0:
        fraction_start = 0.0
        fraction_end = 1.0

    # The trajectory crosses the threshold while rising above it.
    elif start_excess <= 0 < end_excess:
        fraction_start = (
            (threshold - scaled_start)
            / (scaled_end - scaled_start)
        )
        fraction_end = 1.0

    # The trajectory falls back below the threshold.
    elif start_excess > 0 >= end_excess:
        fraction_start = 0.0
        fraction_end = (
            (threshold - scaled_start)
            / (scaled_end - scaled_start)
        )

    else:
        return None

    if fraction_end - fraction_start <= 1e-12:
        return None

    duration = end_time_h - start_time_h

    event_start = (
        start_time_h + fraction_start * duration
    )

    event_end = (
        start_time_h + fraction_end * duration
    )

    event_start_deviation = (
        start_deviation
        + fraction_start
        * (end_deviation - start_deviation)
    )

    event_end_deviation = (
        start_deviation
        + fraction_end
        * (end_deviation - start_deviation)
    )

    if direction == "positive":
        peak_deviation = max(
            event_start_deviation,
            event_end_deviation,
        )
    else:
        peak_deviation = min(
            event_start_deviation,
            event_end_deviation,
        )

    return (
        event_start,
        event_end,
        event_start_deviation,
        event_end_deviation,
        peak_deviation,
    )


def _collect_episodes(
    comparison,
    variable: str,
    unit: str,
    rule: DeviationRule,
    direction: Literal["positive", "negative"],
    deviation_by_time: Mapping[float, float],
) -> list[_EpisodeBuilder]:
    """Find and join continuous exceedance segments in one direction."""

    episodes: list[_EpisodeBuilder] = []

    for start_time_h, end_time_h in comparison.valid_intervals:

        start_deviation = deviation_by_time[start_time_h]
        end_deviation = deviation_by_time[end_time_h]

        segment = _threshold_segment(
            start_time_h=start_time_h,
            end_time_h=end_time_h,
            start_deviation=start_deviation,
            end_deviation=end_deviation,
            threshold=rule.absolute_threshold,
            direction=direction,
        )

        if segment is None:
            continue

        (
            event_start,
            event_end,
            event_start_deviation,
            event_end_deviation,
            peak_deviation,
        ) = segment

        # Merge only when the next exceedance starts exactly where the
        # previous one ended. Missing-data gaps and below-threshold gaps
        # therefore remain separate events.
        if (
            episodes
            and math.isclose(
                episodes[-1].end_time_h,
                event_start,
                rel_tol=0.0,
                abs_tol=1e-9,
            )
        ):
            previous = episodes[-1]

            previous.end_time_h = event_end
            previous.end_deviation = event_end_deviation
            previous.supporting_intervals += 1

            if direction == "positive":
                previous.peak_deviation = max(
                    previous.peak_deviation,
                    peak_deviation,
                )
            else:
                previous.peak_deviation = min(
                    previous.peak_deviation,
                    peak_deviation,
                )

        else:
            episodes.append(
                _EpisodeBuilder(
                    start_time_h=event_start,
                    end_time_h=event_end,
                    start_deviation=event_start_deviation,
                    end_deviation=event_end_deviation,
                    peak_deviation=peak_deviation,
                    supporting_intervals=1,
                )
            )

    return episodes


def detect_deviations(
    comparison: BatchComparison,
    rules: Mapping[str, DeviationRule],
) -> DeviationDetectionResult:
    """Detect sustained deviations from a reference batch.

    Parameters
    ----------
    comparison:
        Output from `compare_batches`.

    rules:
        Mapping from canonical process variable name to an explicit
        DeviationRule. Thresholds use the units stored in the comparison.

    Returns
    -------
    DeviationDetectionResult
        Events include interpolated threshold-crossing times, duration,
        direction, peak deviation, and the number of supporting intervals.

    Notes
    -----
    Detection is performed only over `valid_intervals`. It never connects
    events across an interval omitted due to missing measurements.

    This is descriptive threshold detection, not a root-cause diagnosis.
    """

    if not rules:
        raise DeviationDetectionError(
            "Provide at least one variable-specific deviation rule."
        )

    unknown_variables = sorted(
        set(rules) - set(comparison.variables)
    )

    if unknown_variables:
        raise DeviationDetectionError(
            "Deviation rules reference variables absent from the "
            f"comparison: {', '.join(unknown_variables)}."
        )

    for variable, rule in rules.items():
        _validate_rule(variable, rule)

    events: list[DeviationEvent] = []
    warnings: list[DeviationWarning] = []

    # Rules are explicit. Variables without rules are not analyzed.
    for variable in sorted(comparison.variables):

        if variable not in rules:
            warnings.append(
                DeviationWarning(
                    code="missing_deviation_rule",
                    message=(
                        f"No deviation rule was supplied for {variable}; "
                        "the variable was not analyzed."
                    ),
                    variable=variable,
                )
            )

    for variable in sorted(rules):

        variable_result = comparison.variables[variable]
        rule = rules[variable]

        deviation_by_time = _validate_variable_comparison(
            comparison=variable_result,
            variable=variable,
            overlap_start_h=comparison.overlap_start_h,
            overlap_end_h=comparison.overlap_end_h,
        )

        if variable_result.skipped_duration_h > 1e-12:
            warnings.append(
                DeviationWarning(
                    code="incomplete_comparison_coverage",
                    message=(
                        f"{variable} has only "
                        f"{variable_result.coverage_fraction:.1%} "
                        "valid comparison coverage. Events are detected "
                        "only in supported intervals."
                    ),
                    variable=variable,
                )
            )

        if rule.direction == "both":
            directions = ("positive", "negative")
        else:
            directions = (rule.direction,)

        for direction in directions:

            episodes = _collect_episodes(
                comparison=variable_result,
                variable=variable,
                unit=variable_result.unit,
                rule=rule,
                direction=direction,
                deviation_by_time=deviation_by_time,
            )

            for episode in episodes:

                duration_h = (
                    episode.end_time_h - episode.start_time_h
                )

                if (
                    duration_h + 1e-12
                    < rule.minimum_duration_h
                ):
                    continue

                events.append(
                    DeviationEvent(
                        variable=variable,
                        unit=variable_result.unit,
                        direction=direction,
                        threshold=rule.absolute_threshold,
                        start_time_h=episode.start_time_h,
                        end_time_h=episode.end_time_h,
                        duration_h=duration_h,
                        start_deviation=episode.start_deviation,
                        end_deviation=episode.end_deviation,
                        peak_deviation=episode.peak_deviation,
                        peak_absolute_deviation=abs(
                            episode.peak_deviation
                        ),
                        supporting_intervals=(
                            episode.supporting_intervals
                        ),
                    )
                )

    events.sort(
        key=lambda event: (
            event.start_time_h,
            event.variable,
            event.direction,
        )
    )

    return DeviationDetectionResult(
        reference_batch_id=comparison.reference_batch_id,
        current_batch_id=comparison.current_batch_id,
        analyzed_variables=tuple(sorted(rules)),
        events=tuple(events),
        warnings=tuple(warnings),
    )