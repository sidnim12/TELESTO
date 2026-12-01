"""Descriptive data-quality and missingness profiling for fermentation batches.

This module reports observable properties of an ingested dataset. It does
not impute missing values, infer their causes, apply universal process
limits, or assign a subjective quality score.
"""

import math
from dataclasses import dataclass
from statistics import fmean, median, pstdev
from typing import Mapping

from biocontrolos.data.ingestion import (
    FermentationDataset,
    ValidationIssue,
)


class DataQualityError(ValueError):
    """Raised when a dataset cannot be profiled safely."""


@dataclass(frozen=True)
class MissingRun:
    """A consecutive run of missing measurements for one variable.

    start_index and end_index are zero-based positions in the dataset.
    Both positions are inclusive.
    """

    start_index: int
    end_index: int
    start_time_h: float
    end_time_h: float
    missing_count: int


@dataclass(frozen=True)
class TimeGap:
    """A gap between two consecutive recorded time points."""

    start_time_h: float
    end_time_h: float
    duration_h: float


@dataclass(frozen=True)
class VariableQualityProfile:
    """Descriptive completeness and value statistics for one variable."""

    variable: str
    unit: str

    row_count: int
    observed_count: int
    missing_count: int
    missing_fraction: float

    zero_count: int

    min_value: float | None
    max_value: float | None
    mean_value: float | None
    median_value: float | None
    population_std: float | None

    first_observed_time_h: float | None
    last_observed_time_h: float | None

    missing_runs: tuple[MissingRun, ...]


@dataclass(frozen=True)
class SamplingQualityProfile:
    """Descriptive statistics of the dataset's sampling intervals."""

    interval_count: int

    min_interval_h: float | None
    median_interval_h: float | None
    mean_interval_h: float | None
    max_interval_h: float | None

    maximum_gap_threshold_h: float | None
    gaps_exceeding_threshold: tuple[TimeGap, ...]


@dataclass(frozen=True)
class DataQualityFinding:
    """An evidence-based observation about dataset completeness or timing."""

    code: str
    message: str

    variable: str | None = None
    start_time_h: float | None = None
    end_time_h: float | None = None


@dataclass(frozen=True)
class DatasetQualityProfile:
    """Complete descriptive quality profile for one fermentation dataset."""

    batch_id: str
    source_path: str

    row_count: int
    variable_count: int
    duration_h: float

    total_measurement_cells: int
    observed_measurement_cells: int
    missing_measurement_cells: int
    measurement_completeness_fraction: float

    rows_with_missing_measurements: int
    row_missingness_fraction: float

    variable_profiles: Mapping[str, VariableQualityProfile]
    sampling: SamplingQualityProfile

    findings: tuple[DataQualityFinding, ...]
    ingestion_warnings: tuple[ValidationIssue, ...]


def _validate_maximum_gap(maximum_gap_h: float | None) -> None:
    """Validate an optional caller-supplied time-gap threshold."""

    if maximum_gap_h is None:
        return

    if isinstance(maximum_gap_h, bool):
        raise DataQualityError(
            "maximum_gap_h must be a finite positive number or None."
        )

    try:
        value = float(maximum_gap_h)
    except (TypeError, ValueError) as exc:
        raise DataQualityError(
            "maximum_gap_h must be a finite positive number or None."
        ) from exc

    if not math.isfinite(value) or value <= 0:
        raise DataQualityError(
            "maximum_gap_h must be a finite positive number or None."
        )


def _validate_dataset(
    dataset: FermentationDataset,
) -> tuple[
    tuple[float, ...],
    dict[str, tuple[float | None, ...]],
]:
    """Validate and normalize the dataset without modifying the source."""

    if not isinstance(dataset, FermentationDataset):
        raise DataQualityError(
            "dataset must be a FermentationDataset instance."
        )

    if not dataset.time_h:
        raise DataQualityError(
            "The dataset must contain at least one time point."
        )

    try:
        times = tuple(float(value) for value in dataset.time_h)
    except (TypeError, ValueError) as exc:
        raise DataQualityError(
            "Time values must be numeric."
        ) from exc

    for index, time_h in enumerate(times):
        if not math.isfinite(time_h):
            raise DataQualityError(
                f"Time at position {index} is not finite."
            )

        if index > 0 and time_h <= times[index - 1]:
            raise DataQualityError(
                "Time values must be strictly increasing."
            )

    if not dataset.measurements:
        raise DataQualityError(
            "The dataset must contain at least one process variable."
        )

    normalized: dict[str, tuple[float | None, ...]] = {}

    for variable, raw_values in dataset.measurements.items():
        if not isinstance(variable, str) or not variable.strip():
            raise DataQualityError(
                "Every process variable must have a non-empty name."
            )

        if len(raw_values) != len(times):
            raise DataQualityError(
                f"{variable} has {len(raw_values)} measurements, "
                f"but the dataset has {len(times)} time points."
            )

        unit = dataset.units.get(variable)
        if not isinstance(unit, str) or not unit.strip():
            raise DataQualityError(
                f"Unit metadata is missing for {variable}."
            )

        values: list[float | None] = []

        for index, raw_value in enumerate(raw_values):
            if raw_value is None:
                values.append(None)
                continue

            try:
                value = float(raw_value)
            except (TypeError, ValueError) as exc:
                raise DataQualityError(
                    f"{variable} at position {index} is not numeric."
                ) from exc

            if not math.isfinite(value):
                raise DataQualityError(
                    f"{variable} at position {index} is not finite."
                )

            values.append(value)

        normalized[variable] = tuple(values)

    return times, normalized


def _find_missing_runs(
    times: tuple[float, ...],
    values: tuple[float | None, ...],
) -> tuple[MissingRun, ...]:
    """Find consecutive missing-value runs without bridging observations."""

    runs: list[MissingRun] = []
    run_start: int | None = None

    for index in range(len(values) + 1):
        is_missing = (
            index < len(values)
            and values[index] is None
        )

        if is_missing and run_start is None:
            run_start = index

        elif not is_missing and run_start is not None:
            run_end = index - 1

            runs.append(
                MissingRun(
                    start_index=run_start,
                    end_index=run_end,
                    start_time_h=times[run_start],
                    end_time_h=times[run_end],
                    missing_count=run_end - run_start + 1,
                )
            )

            run_start = None

    return tuple(runs)


def _profile_variable(
    variable: str,
    unit: str,
    times: tuple[float, ...],
    values: tuple[float | None, ...],
) -> VariableQualityProfile:
    """Calculate descriptive statistics for observed values only."""

    observed = [
        float(value)
        for value in values
        if value is not None
    ]

    missing_count = len(values) - len(observed)
    observed_count = len(observed)

    if observed:
        observed_positions = [
            index
            for index, value in enumerate(values)
            if value is not None
        ]

        min_value = min(observed)
        max_value = max(observed)
        mean_value = fmean(observed)
        median_value = median(observed)
        population_std = pstdev(observed)

        first_observed_time = times[observed_positions[0]]
        last_observed_time = times[observed_positions[-1]]
    else:
        min_value = None
        max_value = None
        mean_value = None
        median_value = None
        population_std = None
        first_observed_time = None
        last_observed_time = None

    return VariableQualityProfile(
        variable=variable,
        unit=unit,
        row_count=len(values),
        observed_count=observed_count,
        missing_count=missing_count,
        missing_fraction=missing_count / len(values),
        zero_count=sum(value == 0.0 for value in observed),
        min_value=min_value,
        max_value=max_value,
        mean_value=mean_value,
        median_value=median_value,
        population_std=population_std,
        first_observed_time_h=first_observed_time,
        last_observed_time_h=last_observed_time,
        missing_runs=_find_missing_runs(times, values),
    )


def _profile_sampling(
    times: tuple[float, ...],
    maximum_gap_h: float | None,
) -> SamplingQualityProfile:
    """Summarize sampling intervals and optionally identify configured gaps."""

    intervals = tuple(
        right - left
        for left, right in zip(times, times[1:])
    )

    if intervals:
        min_interval = min(intervals)
        median_interval = median(intervals)
        mean_interval = fmean(intervals)
        max_interval = max(intervals)
    else:
        min_interval = None
        median_interval = None
        mean_interval = None
        max_interval = None

    gaps: tuple[TimeGap, ...] = ()

    if maximum_gap_h is not None:
        gaps = tuple(
            TimeGap(
                start_time_h=left,
                end_time_h=right,
                duration_h=right - left,
            )
            for left, right in zip(times, times[1:])
            if right - left > maximum_gap_h
        )

    return SamplingQualityProfile(
        interval_count=len(intervals),
        min_interval_h=min_interval,
        median_interval_h=median_interval,
        mean_interval_h=mean_interval,
        max_interval_h=max_interval,
        maximum_gap_threshold_h=maximum_gap_h,
        gaps_exceeding_threshold=gaps,
    )


def profile_dataset_quality(
    dataset: FermentationDataset,
    maximum_gap_h: float | None = None,
) -> DatasetQualityProfile:
    """Create a descriptive data-quality profile for one batch.

    Missing measurements remain missing. Statistics are calculated only
    from observed values.

    A time gap is flagged only when the caller supplies maximum_gap_h.
    The threshold is a user-provided review criterion, not a universal
    fermentation sampling limit.

    Exact zero values are counted descriptively; they are not automatically
    interpreted as invalid measurements.

    The function does not modify the dataset or its source CSV.
    """

    _validate_maximum_gap(maximum_gap_h)
    times, measurements = _validate_dataset(dataset)

    row_count = len(times)
    variable_count = len(measurements)

    profiles: dict[str, VariableQualityProfile] = {}

    for variable, values in measurements.items():
        profiles[variable] = _profile_variable(
            variable=variable,
            unit=dataset.units[variable],
            times=times,
            values=values,
        )

    total_cells = row_count * variable_count
    missing_cells = sum(
        profile.missing_count
        for profile in profiles.values()
    )
    observed_cells = total_cells - missing_cells

    rows_with_missing = sum(
        any(
            measurements[variable][row_index] is None
            for variable in measurements
        )
        for row_index in range(row_count)
    )

    sampling = _profile_sampling(
        times=times,
        maximum_gap_h=maximum_gap_h,
    )

    findings: list[DataQualityFinding] = []

    for variable, profile in profiles.items():
        if profile.missing_count == 0:
            continue

        if profile.observed_count == 0:
            findings.append(
                DataQualityFinding(
                    code="all_measurements_missing",
                    variable=variable,
                    message=(
                        f"All {profile.row_count} measurements for "
                        f"{variable} are missing."
                    ),
                )
            )
        else:
            findings.append(
                DataQualityFinding(
                    code="missing_measurements",
                    variable=variable,
                    message=(
                        f"{profile.missing_count} of {profile.row_count} "
                        f"measurements are missing for {variable} "
                        f"({profile.missing_fraction:.1%})."
                    ),
                )
            )

    for gap in sampling.gaps_exceeding_threshold:
        findings.append(
            DataQualityFinding(
                code="time_gap_exceeds_threshold",
                message=(
                    f"Recorded sampling interval from "
                    f"{gap.start_time_h:.3f} h to {gap.end_time_h:.3f} h "
                    f"is {gap.duration_h:.3f} h, exceeding the configured "
                    f"threshold of {maximum_gap_h:.3f} h."
                ),
                start_time_h=gap.start_time_h,
                end_time_h=gap.end_time_h,
            )
        )

    batch_id_value = dataset.metadata.get("batch_id")
    batch_id = (
        str(batch_id_value)
        if batch_id_value
        else dataset.source_path
    )

    return DatasetQualityProfile(
        batch_id=batch_id,
        source_path=dataset.source_path,
        row_count=row_count,
        variable_count=variable_count,
        duration_h=times[-1] - times[0],
        total_measurement_cells=total_cells,
        observed_measurement_cells=observed_cells,
        missing_measurement_cells=missing_cells,
        measurement_completeness_fraction=(
            observed_cells / total_cells
        ),
        rows_with_missing_measurements=rows_with_missing,
        row_missingness_fraction=rows_with_missing / row_count,
        variable_profiles=profiles,
        sampling=sampling,
        findings=tuple(findings),
        ingestion_warnings=tuple(dataset.warnings),
    )