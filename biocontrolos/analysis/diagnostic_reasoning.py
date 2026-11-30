"""Evidence-based diagnostic pattern assessment for fermentation batches.

This module detects co-occurring, user-defined deviation signatures.

It does not establish biological mechanisms, identify proven root causes,
or recommend process interventions.

Patterns are descriptive and must be validated against domain knowledge
and authorized historical process data before operational use.
"""

from dataclasses import dataclass
import math
from typing import Literal, Mapping, Sequence

from .batch_comparison import BatchComparison
from .deviation_detection import DeviationDetectionResult


SignalDirection = Literal["positive", "negative"]

EvidenceStatus = Literal[
    "supporting",
    "contradicting",
    "no_qualifying_deviation",
    "unobserved",
    "ambiguous",
]


INTERPRETATION_NOTE = (
    "This is an observational pattern match, not a confirmed biological "
    "mechanism or causal diagnosis. Correlation between process variables "
    "does not establish causation."
)


class DiagnosticReasoningError(ValueError):
    """Raised when diagnostic reasoning inputs are invalid."""


@dataclass(frozen=True)
class DiagnosticPattern:
    """A configurable multi-variable deviation signature.

    expected_directions maps each canonical variable to the direction
    expected in the descriptive pattern.

    minimum_supporting_variables specifies how many variables must show
    the expected deviation simultaneously before a pattern is reported.
    At least two supporting variables are required.
    """

    pattern_id: str
    title: str
    description: str
    expected_directions: Mapping[str, SignalDirection]
    minimum_supporting_variables: int = 2


@dataclass(frozen=True)
class DiagnosticEvidence:
    """Evidence status for one variable during a diagnostic time window."""

    variable: str
    unit: str
    expected_direction: SignalDirection
    status: EvidenceStatus
    observed_direction: SignalDirection | None
    event_start_time_h: float | None
    event_end_time_h: float | None
    threshold: float | None
    peak_deviation: float | None


@dataclass(frozen=True)
class DiagnosticHypothesis:
    """One time-localized descriptive pattern match."""

    hypothesis_id: str
    pattern_id: str
    title: str
    description: str
    start_time_h: float
    end_time_h: float
    duration_h: float
    supporting_variables: tuple[str, ...]
    contradicting_variables: tuple[str, ...]
    no_qualifying_deviation_variables: tuple[str, ...]
    ambiguous_variables: tuple[str, ...]
    unobserved_variables: tuple[str, ...]
    supporting_variable_count: int
    contradicting_variable_count: int
    total_signal_count: int
    observed_signal_count: int
    data_coverage_fraction: float
    evidence: tuple[DiagnosticEvidence, ...]
    interpretation_note: str = INTERPRETATION_NOTE


@dataclass(frozen=True)
class DiagnosticWarning:
    """A limitation encountered during diagnostic assessment."""

    code: str
    message: str
    variable: str | None = None
    pattern_id: str | None = None


@dataclass(frozen=True)
class DiagnosticAssessment:
    """Results of assessing configured patterns against batch deviations."""

    reference_batch_id: str
    current_batch_id: str
    assessed_patterns: tuple[str, ...]
    hypotheses: tuple[DiagnosticHypothesis, ...]
    warnings: tuple[DiagnosticWarning, ...]


@dataclass
class _HypothesisSegment:
    """Mutable internal representation of a matching time segment."""

    start_time_h: float
    end_time_h: float
    evidence: tuple[DiagnosticEvidence, ...]


def _merge_intervals(
    intervals: Sequence[tuple[float, float]],
) -> tuple[tuple[float, float], ...]:
    """Merge overlapping or exactly adjacent supported intervals."""

    if not intervals:
        return ()

    ordered = sorted(intervals)
    merged: list[list[float]] = []

    for start_time_h, end_time_h in ordered:
        if not merged:
            merged.append([start_time_h, end_time_h])
            continue

        previous = merged[-1]
        if start_time_h <= previous[1] + 1e-9:
            previous[1] = max(previous[1], end_time_h)
        else:
            merged.append([start_time_h, end_time_h])

    return tuple((start, end) for start, end in merged)


def _is_covered(
    time_h: float,
    intervals: Sequence[tuple[float, float]],
) -> bool:
    """Return whether a time lies inside a valid comparison interval."""

    return any(start <= time_h < end for start, end in intervals)


def _validate_patterns(
    comparison: BatchComparison,
    patterns: Sequence[DiagnosticPattern],
) -> None:
    """Validate diagnostic pattern definitions."""

    if not patterns:
        raise DiagnosticReasoningError(
            "Provide at least one diagnostic pattern."
        )

    pattern_ids: set[str] = set()
    available_variables = set(comparison.variables)

    for pattern in patterns:
        if not isinstance(pattern, DiagnosticPattern):
            raise DiagnosticReasoningError(
                "Every pattern must be a DiagnosticPattern."
            )

        if (
            not isinstance(pattern.pattern_id, str)
            or not pattern.pattern_id.strip()
        ):
            raise DiagnosticReasoningError(
                "Every diagnostic pattern needs a non-empty pattern_id."
            )

        if pattern.pattern_id in pattern_ids:
            raise DiagnosticReasoningError(
                f"Duplicate diagnostic pattern_id: {pattern.pattern_id!r}."
            )
        pattern_ids.add(pattern.pattern_id)

        if not isinstance(pattern.title, str) or not pattern.title.strip():
            raise DiagnosticReasoningError(
                f"Pattern {pattern.pattern_id!r} needs a non-empty title."
            )

        if (
            not isinstance(pattern.description, str)
            or not pattern.description.strip()
        ):
            raise DiagnosticReasoningError(
                f"Pattern {pattern.pattern_id!r} needs a description."
            )

        if not isinstance(pattern.expected_directions, Mapping):
            raise DiagnosticReasoningError(
                f"Pattern {pattern.pattern_id!r} must define "
                "expected_directions as a mapping."
            )

        if len(pattern.expected_directions) < 2:
            raise DiagnosticReasoningError(
                f"Pattern {pattern.pattern_id!r} must contain at least "
                "two variables for cross-variable assessment."
            )

        minimum = pattern.minimum_supporting_variables
        if (
            isinstance(minimum, bool)
            or not isinstance(minimum, int)
            or minimum < 2
        ):
            raise DiagnosticReasoningError(
                f"Pattern {pattern.pattern_id!r} must require at least "
                "two supporting variables."
            )

        if minimum > len(pattern.expected_directions):
            raise DiagnosticReasoningError(
                f"Pattern {pattern.pattern_id!r} requires more supporting "
                "variables than it defines."
            )

        unknown_variables = (
            set(pattern.expected_directions) - available_variables
        )
        if unknown_variables:
            names = ", ".join(sorted(unknown_variables))
            raise DiagnosticReasoningError(
                f"Pattern {pattern.pattern_id!r} references variables "
                f"absent from the comparison: {names}."
            )

        for variable, direction in pattern.expected_directions.items():
            if direction not in ("positive", "negative"):
                raise DiagnosticReasoningError(
                    f"Invalid expected direction {direction!r} "
                    f"for {variable!r} in pattern {pattern.pattern_id!r}."
                )


def _validate_inputs(
    comparison: BatchComparison,
    detection: DeviationDetectionResult,
) -> None:
    """Validate consistency between comparison and deviation results."""

    if (
        comparison.reference_batch_id != detection.reference_batch_id
        or comparison.current_batch_id != detection.current_batch_id
    ):
        raise DiagnosticReasoningError(
            "Batch identifiers in the comparison and deviation "
            "results do not match."
        )

    analyzed_variables = set(detection.analyzed_variables)
    unknown_analyzed = analyzed_variables - set(comparison.variables)
    if unknown_analyzed:
        raise DiagnosticReasoningError(
            "Deviation results contain variables absent from "
            "the batch comparison."
        )

    for event in detection.events:
        if event.variable not in comparison.variables:
            raise DiagnosticReasoningError(
                f"Deviation event references unknown variable "
                f"{event.variable!r}."
            )

        if event.variable not in analyzed_variables:
            raise DiagnosticReasoningError(
                f"Deviation event for {event.variable!r} exists, "
                "but the variable is not listed as analyzed."
            )

        if event.direction not in ("positive", "negative"):
            raise DiagnosticReasoningError(
                f"Invalid deviation direction for {event.variable!r}."
            )

        numeric_values = (
            event.start_time_h,
            event.end_time_h,
            event.duration_h,
            event.threshold,
            event.peak_deviation,
        )
        if any(not math.isfinite(float(value)) for value in numeric_values):
            raise DiagnosticReasoningError(
                f"Deviation event for {event.variable!r} "
                "contains non-finite values."
            )

        if event.start_time_h >= event.end_time_h:
            raise DiagnosticReasoningError(
                f"Deviation event for {event.variable!r} "
                "has an invalid time interval."
            )

        if event.threshold <= 0:
            raise DiagnosticReasoningError(
                f"Deviation event for {event.variable!r} "
                "has a non-positive threshold."
            )

        expected_duration = event.end_time_h - event.start_time_h
        if not math.isclose(
            event.duration_h,
            expected_duration,
            rel_tol=1e-9,
            abs_tol=1e-9,
        ):
            raise DiagnosticReasoningError(
                f"Deviation event for {event.variable!r} "
                "has inconsistent duration metadata."
            )

        variable_result = comparison.variables[event.variable]
        if event.unit != variable_result.unit:
            raise DiagnosticReasoningError(
                f"Deviation event unit for {event.variable!r} "
                "does not match the batch comparison."
            )

        if (
            event.start_time_h < comparison.overlap_start_h - 1e-9
            or event.end_time_h > comparison.overlap_end_h + 1e-9
        ):
            raise DiagnosticReasoningError(
                f"Deviation event for {event.variable!r} "
                "lies outside the shared comparison interval."
            )

        supported_intervals = _merge_intervals(
            variable_result.valid_intervals
        )
        fully_supported = any(
            event.start_time_h >= start - 1e-9
            and event.end_time_h <= end + 1e-9
            for start, end in supported_intervals
        )
        if not fully_supported:
            raise DiagnosticReasoningError(
                f"Deviation event for {event.variable!r} "
                "extends beyond its valid comparison coverage."
            )


def _evidence_for_variable(
    variable: str,
    expected_direction: SignalDirection,
    time_h: float,
    comparison: BatchComparison,
    detection: DeviationDetectionResult,
) -> DiagnosticEvidence:
    """Classify one variable's evidence at a given time."""

    variable_result = comparison.variables[variable]

    if variable not in detection.analyzed_variables:
        return DiagnosticEvidence(
            variable=variable,
            unit=variable_result.unit,
            expected_direction=expected_direction,
            status="unobserved",
            observed_direction=None,
            event_start_time_h=None,
            event_end_time_h=None,
            threshold=None,
            peak_deviation=None,
        )

    if not _is_covered(time_h, variable_result.valid_intervals):
        return DiagnosticEvidence(
            variable=variable,
            unit=variable_result.unit,
            expected_direction=expected_direction,
            status="unobserved",
            observed_direction=None,
            event_start_time_h=None,
            event_end_time_h=None,
            threshold=None,
            peak_deviation=None,
        )

    active_events = [
        event
        for event in detection.events
        if (
            event.variable == variable
            and event.start_time_h <= time_h < event.end_time_h
        )
    ]

    if not active_events:
        return DiagnosticEvidence(
            variable=variable,
            unit=variable_result.unit,
            expected_direction=expected_direction,
            status="no_qualifying_deviation",
            observed_direction=None,
            event_start_time_h=None,
            event_end_time_h=None,
            threshold=None,
            peak_deviation=None,
        )

    if len(active_events) != 1:
        return DiagnosticEvidence(
            variable=variable,
            unit=variable_result.unit,
            expected_direction=expected_direction,
            status="ambiguous",
            observed_direction=None,
            event_start_time_h=None,
            event_end_time_h=None,
            threshold=None,
            peak_deviation=None,
        )

    event = active_events[0]
    status: EvidenceStatus = (
        "supporting"
        if event.direction == expected_direction
        else "contradicting"
    )

    return DiagnosticEvidence(
        variable=variable,
        unit=variable_result.unit,
        expected_direction=expected_direction,
        status=status,
        observed_direction=event.direction,
        event_start_time_h=event.start_time_h,
        event_end_time_h=event.end_time_h,
        threshold=event.threshold,
        peak_deviation=event.peak_deviation,
    )


def _build_hypotheses_for_pattern(
    comparison: BatchComparison,
    detection: DeviationDetectionResult,
    pattern: DiagnosticPattern,
) -> list[DiagnosticHypothesis]:
    """Find time windows in which a pattern has enough support."""

    breakpoints: set[float] = {
        comparison.overlap_start_h,
        comparison.overlap_end_h,
    }

    for variable in pattern.expected_directions:
        variable_result = comparison.variables[variable]

        for start_time_h, end_time_h in variable_result.valid_intervals:
            breakpoints.add(start_time_h)
            breakpoints.add(end_time_h)

        for event in detection.events:
            if event.variable == variable:
                breakpoints.add(event.start_time_h)
                breakpoints.add(event.end_time_h)

    ordered_breakpoints = sorted(breakpoints)
    matching_segments: list[_HypothesisSegment] = []

    # IMPORTANT: both slices have the same length. Do not change this to
    # zip(ordered_breakpoints, ordered_breakpoints[1:], strict=True).
    for start_time_h, end_time_h in zip(
        ordered_breakpoints[:-1],
        ordered_breakpoints[1:],
        strict=True,
    ):
        if end_time_h <= start_time_h:
            continue

        midpoint = (start_time_h + end_time_h) / 2.0

        evidence = tuple(
            _evidence_for_variable(
                variable=variable,
                expected_direction=expected_direction,
                time_h=midpoint,
                comparison=comparison,
                detection=detection,
            )
            for variable, expected_direction
            in sorted(pattern.expected_directions.items())
        )

        supporting_count = sum(
            item.status == "supporting"
            for item in evidence
        )

        if supporting_count < pattern.minimum_supporting_variables:
            continue

        if (
            matching_segments
            and math.isclose(
                matching_segments[-1].end_time_h,
                start_time_h,
                rel_tol=0.0,
                abs_tol=1e-9,
            )
            and matching_segments[-1].evidence == evidence
        ):
            matching_segments[-1].end_time_h = end_time_h
        else:
            matching_segments.append(
                _HypothesisSegment(
                    start_time_h=start_time_h,
                    end_time_h=end_time_h,
                    evidence=evidence,
                )
            )

    hypotheses: list[DiagnosticHypothesis] = []

    for index, segment in enumerate(matching_segments, start=1):
        supporting = tuple(
            item.variable
            for item in segment.evidence
            if item.status == "supporting"
        )
        contradicting = tuple(
            item.variable
            for item in segment.evidence
            if item.status == "contradicting"
        )
        unchanged = tuple(
            item.variable
            for item in segment.evidence
            if item.status == "no_qualifying_deviation"
        )
        ambiguous = tuple(
            item.variable
            for item in segment.evidence
            if item.status == "ambiguous"
        )
        unobserved = tuple(
            item.variable
            for item in segment.evidence
            if item.status == "unobserved"
        )

        observed_count = len(segment.evidence) - len(unobserved)
        total_count = len(segment.evidence)
        coverage_fraction = (
            observed_count / total_count if total_count else 0.0
        )

        hypotheses.append(
            DiagnosticHypothesis(
                hypothesis_id=f"{pattern.pattern_id}:{index:03d}",
                pattern_id=pattern.pattern_id,
                title=pattern.title,
                description=pattern.description,
                start_time_h=segment.start_time_h,
                end_time_h=segment.end_time_h,
                duration_h=(
                    segment.end_time_h - segment.start_time_h
                ),
                supporting_variables=supporting,
                contradicting_variables=contradicting,
                no_qualifying_deviation_variables=unchanged,
                ambiguous_variables=ambiguous,
                unobserved_variables=unobserved,
                supporting_variable_count=len(supporting),
                contradicting_variable_count=len(contradicting),
                total_signal_count=total_count,
                observed_signal_count=observed_count,
                data_coverage_fraction=coverage_fraction,
                evidence=segment.evidence,
            )
        )

    return hypotheses


def assess_diagnostic_patterns(
    comparison: BatchComparison,
    detection: DeviationDetectionResult,
    patterns: Sequence[DiagnosticPattern],
) -> DiagnosticAssessment:
    """Assess user-defined multi-variable patterns against detected events.

    A pattern is reported only when the configured minimum number of
    expected deviation directions are simultaneously present.

    Opposite-direction deviations are reported as contradicting evidence.
    Variables with valid data but no threshold-crossing event are reported
    separately from ambiguous or unobserved variables.

    No probability or causal confidence is inferred.
    """

    _validate_inputs(comparison, detection)
    _validate_patterns(comparison, patterns)

    all_hypotheses: list[DiagnosticHypothesis] = []
    warnings: list[DiagnosticWarning] = []

    for warning in detection.warnings:
        warnings.append(
            DiagnosticWarning(
                code=warning.code,
                message=warning.message,
                variable=warning.variable,
            )
        )

    for pattern in patterns:
        pattern_hypotheses = _build_hypotheses_for_pattern(
            comparison=comparison,
            detection=detection,
            pattern=pattern,
        )

        if not pattern_hypotheses:
            warnings.append(
                DiagnosticWarning(
                    code="pattern_not_detected",
                    message=(
                        f"No time interval met the minimum supporting "
                        f"signal requirement for pattern "
                        f"{pattern.pattern_id!r}. This does not establish "
                        "that a particular process cause is absent."
                    ),
                    pattern_id=pattern.pattern_id,
                )
            )

        all_hypotheses.extend(pattern_hypotheses)

    all_hypotheses.sort(
        key=lambda item: (
            item.start_time_h,
            item.pattern_id,
            item.end_time_h,
        )
    )

    return DiagnosticAssessment(
        reference_batch_id=comparison.reference_batch_id,
        current_batch_id=comparison.current_batch_id,
        assessed_patterns=tuple(
            pattern.pattern_id for pattern in patterns
        ),
        hypotheses=tuple(all_hypotheses),
        warnings=tuple(warnings),
    )
