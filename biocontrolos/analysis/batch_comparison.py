
"""Reference-based comparison of historical fermentation batches.

This module performs descriptive trajectory comparisons. It does not infer
biological causes, establish process safety, or recommend control actions.
"""

from bisect import bisect_left
from dataclasses import dataclass
import math
from typing import Mapping, Sequence

from biocontrolos.data.ingestion import FermentationDataset


class BatchComparisonError(ValueError):
    """Raised when two batches cannot be compared safely."""


@dataclass(frozen=True)
class ComparisonWarning:
    """A limitation encountered during batch comparison."""

    code: str
    message: str
    variable: str | None = None


@dataclass(frozen=True)
class VariableComparison:
    """Comparison metrics and aligned measurements for one variable."""

    variable: str
    unit: str
    time_h: tuple[float, ...]
    reference_values: tuple[float, ...]
    current_values: tuple[float, ...]
    deviations: tuple[float, ...]
    mae: float
    rmse: float
    max_absolute_deviation: float
    signed_bias: float
    compared_points: int
    skipped_grid_points: int


@dataclass(frozen=True)
class BatchComparison:
    """Comparison result for a current batch against a reference batch."""

    reference_batch_id: str
    current_batch_id: str
    overlap_start_h: float
    overlap_end_h: float
    variables: Mapping[str, VariableComparison]
    warnings: tuple[ComparisonWarning, ...]


def _batch_id(dataset: FermentationDataset) -> str:
    """Return a known batch identifier, falling back to its source path."""
    return dataset.metadata.get("batch_id") or dataset.source_path


def _validate_dataset(dataset: FermentationDataset, label: str) -> None:
    """Validate dataset structure before performing numerical operations."""
    times = dataset.time_h

    if len(times) < 2:
        raise BatchComparisonError(
            f"{label} must contain at least two time points."
        )

    if any(not math.isfinite(float(t)) for t in times):
        raise BatchComparisonError(
            f"{label} contains non-finite time values."
        )

    if any(right <= left for left, right in zip(times, times[1:])):
        raise BatchComparisonError(
            f"{label} time values must be strictly increasing."
        )

    if not dataset.measurements:
        raise BatchComparisonError(
            f"{label} contains no process measurements."
        )

    for variable, values in dataset.measurements.items():
        if len(values) != len(times):
            raise BatchComparisonError(
                f"{label}: {variable} has {len(values)} values, "
                f"but time has {len(times)} points."
            )

        for value in values:
            if value is not None and not math.isfinite(float(value)):
                raise BatchComparisonError(
                    f"{label}: {variable} contains a non-finite value."
                )


def _interpolate(
    target_time: float,
    times: tuple[float, ...],
    values: tuple[float | None, ...],
) -> float | None:
    """Interpolate between adjacent valid measurements without extrapolation.

    An exact timestamp with a missing measurement remains missing.
    Interpolation never bridges across a missing source measurement.
    """
    position = bisect_left(times, target_time)

    if position < len(times) and times[position] == target_time:
        value = values[position]
        return None if value is None else float(value)

    if position == 0 or position == len(times):
        return None

    left_time = times[position - 1]
    right_time = times[position]
    left_value = values[position - 1]
    right_value = values[position]

    if left_value is None or right_value is None:
        return None

    fraction = (target_time - left_time) / (right_time - left_time)

    return float(left_value) + fraction * (
        float(right_value) - float(left_value)
    )


def _compare_variable(
    variable: str,
    unit: str,
    reference_times: tuple[float, ...],
    reference_values: tuple[float | None, ...],
    current_times: tuple[float, ...],
    current_values: tuple[float | None, ...],
    comparison_grid: tuple[float, ...],
) -> VariableComparison | None:
    """Align one variable and compute descriptive comparison metrics."""
    paired_times: list[float] = []
    paired_reference: list[float] = []
    paired_current: list[float] = []

    for time_h in comparison_grid:
        ref_value = _interpolate(
            time_h, reference_times, reference_values
        )
        cur_value = _interpolate(
            time_h, current_times, current_values
        )

        if ref_value is None or cur_value is None:
            continue

        paired_times.append(time_h)
        paired_reference.append(ref_value)
        paired_current.append(cur_value)

    count = len(paired_times)

    # Two or more paired observations are needed for a trajectory comparison.
    if count < 2:
        return None

    deviations = tuple(
        current - reference
        for reference, current in zip(
            paired_reference, paired_current, strict=True
        )
    )

    absolute_errors = tuple(abs(value) for value in deviations)

    mae = sum(absolute_errors) / count
    rmse = math.sqrt(
        sum(value * value for value in deviations) / count
    )
    max_absolute_deviation = max(absolute_errors)
    signed_bias = sum(deviations) / count

    return VariableComparison(
        variable=variable,
        unit=unit,
        time_h=tuple(paired_times),
        reference_values=tuple(paired_reference),
        current_values=tuple(paired_current),
        deviations=deviations,
        mae=mae,
        rmse=rmse,
        max_absolute_deviation=max_absolute_deviation,
        signed_bias=signed_bias,
        compared_points=count,
        skipped_grid_points=len(comparison_grid) - count,
    )


def compare_batches(
    reference: FermentationDataset,
    current: FermentationDataset,
    variables: Sequence[str] | None = None,
) -> BatchComparison:
    """Compare a current batch against a reference batch.

    The comparison uses the union of source timestamps inside the shared
    time interval. Linear interpolation is used only between adjacent valid
    measurements. Extrapolation and interpolation across missing values
    are prohibited.

    Units must already match. Unit conversion belongs in the ingestion layer.

    If `variables` is omitted, all variables shared by both batches are used.
    """
    _validate_dataset(reference, "Reference batch")
    _validate_dataset(current, "Current batch")

    overlap_start = max(reference.time_h[0], current.time_h[0])
    overlap_end = min(reference.time_h[-1], current.time_h[-1])

    if overlap_start >= overlap_end:
        raise BatchComparisonError(
            "The batches do not have a positive-duration time overlap."
        )

    reference_names = set(reference.measurements)
    current_names = set(current.measurements)

    warnings: list[ComparisonWarning] = []

    if variables is None:
        selected_variables = sorted(reference_names & current_names)

        for name in sorted(reference_names - current_names):
            warnings.append(
                ComparisonWarning(
                    code="variable_missing_from_current",
                    message=f"{name} is present only in the reference batch.",
                    variable=name,
                )
            )

        for name in sorted(current_names - reference_names):
            warnings.append(
                ComparisonWarning(
                    code="variable_missing_from_reference",
                    message=f"{name} is present only in the current batch.",
                    variable=name,
                )
            )
    else:
        selected_variables = list(variables)

        if not selected_variables:
            raise BatchComparisonError(
                "Select at least one variable to compare."
            )

        if len(selected_variables) != len(set(selected_variables)):
            raise BatchComparisonError(
                "The variable selection contains duplicates."
            )

        for name in selected_variables:
            if name not in reference_names:
                raise BatchComparisonError(
                    f"{name} is missing from the reference batch."
                )
            if name not in current_names:
                raise BatchComparisonError(
                    f"{name} is missing from the current batch."
                )

    if not selected_variables:
        raise BatchComparisonError(
            "The batches have no shared process variables."
        )

    comparison_grid = tuple(
        sorted(
            {
                time_h
                for times in (reference.time_h, current.time_h)
                for time_h in times
                if overlap_start <= time_h <= overlap_end
            }
        )
    )

    if len(comparison_grid) < 2:
        raise BatchComparisonError(
            "The shared time interval contains fewer than two grid points."
        )

    results: dict[str, VariableComparison] = {}

    for variable in selected_variables:
        reference_unit = reference.units.get(variable)
        current_unit = current.units.get(variable)

        if not reference_unit or not current_unit:
            raise BatchComparisonError(
                f"Unit metadata is missing for {variable}."
            )

        if reference_unit != current_unit:
            raise BatchComparisonError(
                f"Cannot compare {variable}: reference unit "
                f"{reference_unit!r} differs from current unit "
                f"{current_unit!r}. Convert units during ingestion first."
            )

        result = _compare_variable(
            variable=variable,
            unit=reference_unit,
            reference_times=reference.time_h,
            reference_values=reference.measurements[variable],
            current_times=current.time_h,
            current_values=current.measurements[variable],
            comparison_grid=comparison_grid,
        )

        if result is None:
            warnings.append(
                ComparisonWarning(
                    code="insufficient_paired_measurements",
                    message=(
                        f"{variable} has fewer than two paired valid "
                        "measurements in the overlapping time interval."
                    ),
                    variable=variable,
                )
            )
            continue

        results[variable] = result

        if result.skipped_grid_points:
            warnings.append(
                ComparisonWarning(
                    code="incomplete_comparison_coverage",
                    message=(
                        f"{variable}: {result.skipped_grid_points} of "
                        f"{len(comparison_grid)} grid points could not "
                        "be compared because measurements were missing."
                    ),
                    variable=variable,
                )
            )

    if not results:
        raise BatchComparisonError(
            "No variables had enough paired valid measurements to compare."
        )

    return BatchComparison(
        reference_batch_id=_batch_id(reference),
        current_batch_id=_batch_id(current),
        overlap_start_h=overlap_start,
        overlap_end_h=overlap_end,
        variables=results,
        warnings=tuple(warnings),
    )
