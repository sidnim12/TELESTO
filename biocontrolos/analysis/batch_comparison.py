"""Reference-based comparison of historical fermentation batches.

This module performs descriptive trajectory comparisons. It does not infer
biological causes, establish process safety, or recommend control actions.

Metrics are integrated over valid time intervals rather than averaged over
the number of observations. This reduces sensitivity to redundant sampling
points when trajectories are piecewise linear.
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

    compared_duration_h: float
    skipped_duration_h: float
    coverage_fraction: float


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


def _validate_dataset(
    dataset: FermentationDataset,
    label: str,
) -> None:
    """Validate dataset structure before performing numerical operations."""

    times = dataset.time_h

    if len(times) < 2:
        raise BatchComparisonError(
            f"{label} must contain at least two time points."
        )

    if any(not math.isfinite(float(time)) for time in times):
        raise BatchComparisonError(
            f"{label} contains non-finite time values."
        )

    if any(
        right <= left
        for left, right in zip(times, times[1:])
    ):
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

    # Exact source timestamp.
    if position < len(times) and times[position] == target_time:
        value = values[position]
        return None if value is None else float(value)

    # Extrapolation is not permitted.
    if position == 0 or position == len(times):
        return None

    left_time = times[position - 1]
    right_time = times[position]

    left_value = values[position - 1]
    right_value = values[position]

    # Never interpolate across a missing measurement.
    if left_value is None or right_value is None:
        return None

    fraction = (
        (target_time - left_time)
        / (right_time - left_time)
    )

    return float(left_value) + fraction * (
        float(right_value) - float(left_value)
    )


def _integrate_absolute_linear_error(
    left_deviation: float,
    right_deviation: float,
    duration: float,
) -> float:
    """Integrate the absolute value of a linearly changing deviation."""

    left_abs = abs(left_deviation)
    right_abs = abs(right_deviation)

    # The deviation crosses zero inside this interval.
    if (
        left_deviation < 0 < right_deviation
        or right_deviation < 0 < left_deviation
    ):
        denominator = left_abs + right_abs

        return (
            duration
            * (left_abs**2 + right_abs**2)
            / (2.0 * denominator)
        )

    # The deviation does not cross zero.
    return duration * (left_abs + right_abs) / 2.0


def _integrate_squared_linear_error(
    left_deviation: float,
    right_deviation: float,
    duration: float,
) -> float:
    """Integrate the square of a linearly changing deviation exactly."""

    return (
        duration
        * (
            left_deviation**2
            + left_deviation * right_deviation
            + right_deviation**2
        )
        / 3.0
    )


def _integrate_signed_linear_error(
    left_deviation: float,
    right_deviation: float,
    duration: float,
) -> float:
    """Integrate a linearly changing signed deviation exactly."""

    return (
        duration
        * (left_deviation + right_deviation)
        / 2.0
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
    """Compare trajectories using time-weighted integrated error.

    The union of source timestamps partitions the shared time interval into
    segments. Each segment contributes only if both batches have valid
    measurements at both endpoints.

    Between adjacent source timestamps, the trajectories are assumed to be
    piecewise linear.

    MAE, RMSE and signed bias are calculated by integrating the deviation
    over valid time intervals and dividing by the valid comparison duration.

    No extrapolation or interpolation across missing values is performed.
    """

    if len(comparison_grid) < 2:
        return None

    total_duration = (
        comparison_grid[-1] - comparison_grid[0]
    )

    if total_duration <= 0:
        return None

    # Evaluate both trajectories at every point in the comparison grid.
    aligned_nodes: list[
        tuple[float | None, float | None]
    ] = []

    for time_h in comparison_grid:

        reference_value = _interpolate(
            time_h,
            reference_times,
            reference_values,
        )

        current_value = _interpolate(
            time_h,
            current_times,
            current_values,
        )

        aligned_nodes.append(
            (reference_value, current_value)
        )

    absolute_error_integral = 0.0
    squared_error_integral = 0.0
    signed_error_integral = 0.0

    compared_duration = 0.0
    maximum_error = 0.0

    # Store indices of nodes belonging to at least one valid interval.
    supported_node_indices: set[int] = set()

    # Compare consecutive intervals.
    for index in range(len(comparison_grid) - 1):

        left_time = comparison_grid[index]
        right_time = comparison_grid[index + 1]

        duration = right_time - left_time

        if duration <= 0:
            continue

        ref_left, cur_left = aligned_nodes[index]
        ref_right, cur_right = aligned_nodes[index + 1]

        # Both batches must have valid values at both endpoints.
        # Because the grid contains every source timestamp, there are no
        # unrepresented source observations inside this interval.
        if any(
            value is None
            for value in (
                ref_left,
                cur_left,
                ref_right,
                cur_right,
            )
        ):
            continue

        deviation_left = cur_left - ref_left
        deviation_right = cur_right - ref_right

        absolute_error_integral += (
            _integrate_absolute_linear_error(
                deviation_left,
                deviation_right,
                duration,
            )
        )

        squared_error_integral += (
            _integrate_squared_linear_error(
                deviation_left,
                deviation_right,
                duration,
            )
        )

        signed_error_integral += (
            _integrate_signed_linear_error(
                deviation_left,
                deviation_right,
                duration,
            )
        )

        maximum_error = max(
            maximum_error,
            abs(deviation_left),
            abs(deviation_right),
        )

        compared_duration += duration

        supported_node_indices.add(index)
        supported_node_indices.add(index + 1)

    # Isolated paired points do not establish a valid comparison interval.
    if compared_duration <= 0:
        return None

    supported_indices = sorted(supported_node_indices)

    paired_times = tuple(
        comparison_grid[index]
        for index in supported_indices
    )

    paired_reference = tuple(
        float(aligned_nodes[index][0])
        for index in supported_indices
    )

    paired_current = tuple(
        float(aligned_nodes[index][1])
        for index in supported_indices
    )

    deviations = tuple(
        current - reference
        for reference, current in zip(
            paired_reference,
            paired_current,
            strict=True,
        )
    )

    # Time-weighted metrics.
    mae = (
        absolute_error_integral / compared_duration
    )

    rmse = math.sqrt(
        squared_error_integral / compared_duration
    )

    signed_bias = (
        signed_error_integral / compared_duration
    )

    skipped_duration = max(
        0.0,
        total_duration - compared_duration,
    )

    coverage_fraction = min(
        1.0,
        compared_duration / total_duration,
    )

    compared_points = len(supported_indices)

    skipped_grid_points = (
        len(comparison_grid) - compared_points
    )

    return VariableComparison(
        variable=variable,
        unit=unit,
        time_h=paired_times,
        reference_values=paired_reference,
        current_values=paired_current,
        deviations=deviations,
        mae=mae,
        rmse=rmse,
        max_absolute_deviation=maximum_error,
        signed_bias=signed_bias,
        compared_points=compared_points,
        skipped_grid_points=skipped_grid_points,
        compared_duration_h=compared_duration,
        skipped_duration_h=skipped_duration,
        coverage_fraction=coverage_fraction,
    )


def compare_batches(
    reference: FermentationDataset,
    current: FermentationDataset,
    variables: Sequence[str] | None = None,
) -> BatchComparison:
    """Compare a current batch against a reference batch.

    The comparison uses the union of source timestamps inside the shared
    time interval.

    Linear interpolation is used only between adjacent valid measurements.
    Extrapolation and interpolation across missing values are prohibited.

    Metrics are integrated over valid time intervals rather than averaged
    over observations. This reduces sensitivity to redundant sampling points
    under the piecewise-linear trajectory assumption.

    Units must already match. Unit conversion belongs in the ingestion layer.

    If `variables` is omitted, all variables shared by both batches are used.
    """

    _validate_dataset(reference, "Reference batch")
    _validate_dataset(current, "Current batch")

    overlap_start = max(
        reference.time_h[0],
        current.time_h[0],
    )

    overlap_end = min(
        reference.time_h[-1],
        current.time_h[-1],
    )

    if overlap_start >= overlap_end:
        raise BatchComparisonError(
            "The batches do not have a positive-duration time overlap."
        )

    reference_names = set(reference.measurements)
    current_names = set(current.measurements)

    warnings: list[ComparisonWarning] = []

    if variables is None:

        selected_variables = sorted(
            reference_names & current_names
        )

        for name in sorted(reference_names - current_names):
            warnings.append(
                ComparisonWarning(
                    code="variable_missing_from_current",
                    message=(
                        f"{name} is present only in the reference batch."
                    ),
                    variable=name,
                )
            )

        for name in sorted(current_names - reference_names):
            warnings.append(
                ComparisonWarning(
                    code="variable_missing_from_reference",
                    message=(
                        f"{name} is present only in the current batch."
                    ),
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

    # Include every source timestamp in the shared time interval.
    # This partitions both piecewise-linear trajectories into intervals
    # on which their difference is also piecewise linear.
    comparison_grid = tuple(
        sorted(
            {
                time_h
                for times in (
                    reference.time_h,
                    current.time_h,
                )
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
                        f"{variable} has insufficient valid paired time "
                        "coverage. At least one positive-duration interval "
                        "with valid measurements from both batches is "
                        "required."
                    ),
                    variable=variable,
                )
            )
            continue

        results[variable] = result

        if (
            result.skipped_grid_points
            or result.skipped_duration_h > 1e-12
        ):
            warnings.append(
                ComparisonWarning(
                    code="incomplete_comparison_coverage",
                    message=(
                        f"{variable}: compared "
                        f"{result.compared_duration_h:.3f} of "
                        f"{overlap_end - overlap_start:.3f} hours. "
                        f"Coverage: {result.coverage_fraction:.1%}."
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