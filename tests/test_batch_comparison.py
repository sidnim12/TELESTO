import pytest

from biocontrolos.analysis import (
    BatchComparisonError,
    compare_batches,
)
from biocontrolos.data.ingestion import FermentationDataset


def make_dataset(
    batch_id: str,
    times: tuple[float, ...],
    values: tuple[float | None, ...],
    unit: str = "g/L",
) -> FermentationDataset:
    """Create a small in-memory dataset for deterministic tests."""

    return FermentationDataset(
        time_h=times,
        measurements={
            "biomass_g_L": values,
        },
        units={
            "biomass_g_L": unit,
        },
        source_units={
            "biomass_g_L": unit,
        },
        source_columns={
            "biomass_g_L": "Biomass",
        },
        metadata={
            "batch_id": batch_id,
        },
        source_path=f"memory://{batch_id}",
        warnings=(),
    )


def test_identical_batches_have_zero_deviation():
    reference = make_dataset(
        "REF-001",
        (0.0, 1.0, 2.0),
        (1.0, 2.0, 3.0),
    )

    current = make_dataset(
        "CUR-001",
        (0.0, 1.0, 2.0),
        (1.0, 2.0, 3.0),
    )

    result = compare_batches(reference, current)

    biomass = result.variables["biomass_g_L"]

    assert result.reference_batch_id == "REF-001"
    assert result.current_batch_id == "CUR-001"

    assert biomass.mae == pytest.approx(0.0)
    assert biomass.rmse == pytest.approx(0.0)
    assert biomass.max_absolute_deviation == pytest.approx(0.0)
    assert biomass.signed_bias == pytest.approx(0.0)

    assert biomass.compared_points == 3
    assert biomass.compared_duration_h == pytest.approx(2.0)
    assert biomass.skipped_duration_h == pytest.approx(0.0)
    assert biomass.coverage_fraction == pytest.approx(1.0)


def test_computes_error_metrics_for_constant_offset():
    reference = make_dataset(
        "REF-002",
        (0.0, 1.0, 2.0),
        (1.0, 2.0, 3.0),
    )

    current = make_dataset(
        "CUR-002",
        (0.0, 1.0, 2.0),
        (1.5, 2.5, 3.5),
    )

    result = compare_batches(reference, current)

    biomass = result.variables["biomass_g_L"]

    assert biomass.mae == pytest.approx(0.5)
    assert biomass.rmse == pytest.approx(0.5)
    assert biomass.max_absolute_deviation == pytest.approx(0.5)
    assert biomass.signed_bias == pytest.approx(0.5)

    assert biomass.compared_duration_h == pytest.approx(2.0)
    assert biomass.coverage_fraction == pytest.approx(1.0)


def test_interpolates_irregular_time_grids_inside_overlap():
    reference = make_dataset(
        "REF-003",
        (0.0, 1.0, 2.0),
        (0.0, 10.0, 20.0),
    )

    current = make_dataset(
        "CUR-003",
        (0.0, 2.0),
        (0.0, 20.0),
    )

    result = compare_batches(reference, current)

    biomass = result.variables["biomass_g_L"]

    assert biomass.time_h == (0.0, 1.0, 2.0)

    assert biomass.current_values == pytest.approx(
        (0.0, 10.0, 20.0)
    )

    assert biomass.mae == pytest.approx(0.0)
    assert biomass.coverage_fraction == pytest.approx(1.0)


def test_compares_only_shared_time_interval_without_extrapolation():
    reference = make_dataset(
        "REF-004",
        (0.0, 1.0, 2.0),
        (0.0, 10.0, 20.0),
    )

    current = make_dataset(
        "CUR-004",
        (1.0, 2.0, 3.0),
        (10.0, 20.0, 30.0),
    )

    result = compare_batches(reference, current)

    biomass = result.variables["biomass_g_L"]

    assert result.overlap_start_h == 1.0
    assert result.overlap_end_h == 2.0

    assert biomass.time_h == (1.0, 2.0)
    assert biomass.mae == pytest.approx(0.0)

    assert biomass.compared_duration_h == pytest.approx(1.0)
    assert biomass.coverage_fraction == pytest.approx(1.0)


def test_missing_measurements_are_not_interpolated_across():
    reference = make_dataset(
        "REF-005",
        (0.0, 1.0, 2.0, 3.0, 4.0),
        (0.0, 10.0, None, 30.0, 40.0),
    )

    current = make_dataset(
        "CUR-005",
        (0.0, 1.0, 2.0, 3.0, 4.0),
        (0.0, 12.0, 20.0, 32.0, 40.0),
    )

    result = compare_batches(reference, current)

    biomass = result.variables["biomass_g_L"]

    assert biomass.compared_points == 4
    assert biomass.skipped_grid_points == 1

    assert biomass.time_h == (0.0, 1.0, 3.0, 4.0)

    assert biomass.compared_duration_h == pytest.approx(2.0)
    assert biomass.skipped_duration_h == pytest.approx(2.0)
    assert biomass.coverage_fraction == pytest.approx(0.5)

    assert biomass.mae == pytest.approx(1.0)
    assert biomass.rmse == pytest.approx(
        (4.0 / 3.0) ** 0.5
    )
    assert biomass.signed_bias == pytest.approx(1.0)
    assert biomass.max_absolute_deviation == pytest.approx(2.0)

    assert any(
        warning.code == "incomplete_comparison_coverage"
        for warning in result.warnings
    )


def test_rejects_incompatible_units():
    reference = make_dataset(
        "REF-006",
        (0.0, 1.0),
        (1.0, 2.0),
        unit="g/L",
    )

    current = make_dataset(
        "CUR-006",
        (0.0, 1.0),
        (1000.0, 2000.0),
        unit="mg/L",
    )

    with pytest.raises(
        BatchComparisonError,
        match="differs",
    ):
        compare_batches(reference, current)


def test_rejects_batches_without_time_overlap():
    reference = make_dataset(
        "REF-007",
        (0.0, 1.0),
        (1.0, 2.0),
    )

    current = make_dataset(
        "CUR-007",
        (2.0, 3.0),
        (2.0, 3.0),
    )

    with pytest.raises(
        BatchComparisonError,
        match="overlap",
    ):
        compare_batches(reference, current)


def test_rejects_malformed_measurement_length():
    reference = make_dataset(
        "REF-008",
        (0.0, 1.0),
        (1.0, 2.0),
    )

    current = FermentationDataset(
        time_h=(0.0, 1.0),
        measurements={
            "biomass_g_L": (1.0,),
        },
        units={
            "biomass_g_L": "g/L",
        },
        source_units={
            "biomass_g_L": "g/L",
        },
        source_columns={
            "biomass_g_L": "Biomass",
        },
        metadata={
            "batch_id": "CUR-008",
        },
        source_path="memory://CUR-008",
        warnings=(),
    )

    with pytest.raises(
        BatchComparisonError,
        match="but time has",
    ):
        compare_batches(reference, current)


def test_metrics_are_invariant_to_redundant_collinear_samples():
    reference = make_dataset(
        "REF-DENSE",
        (0.0, 2.0),
        (0.0, 0.0),
    )

    coarse_current = make_dataset(
        "CUR-COARSE",
        (0.0, 2.0),
        (0.0, 2.0),
    )

    dense_current = make_dataset(
        "CUR-DENSE",
        (0.0, 0.1, 0.2, 0.3, 2.0),
        (0.0, 0.1, 0.2, 0.3, 2.0),
    )

    coarse_result = compare_batches(
        reference,
        coarse_current,
    ).variables["biomass_g_L"]

    dense_result = compare_batches(
        reference,
        dense_current,
    ).variables["biomass_g_L"]

    assert coarse_result.mae == pytest.approx(1.0)
    assert dense_result.mae == pytest.approx(1.0)

    assert coarse_result.rmse == pytest.approx(
        dense_result.rmse
    )

    assert coarse_result.signed_bias == pytest.approx(
        dense_result.signed_bias
    )

    assert coarse_result.compared_duration_h == pytest.approx(
        dense_result.compared_duration_h
    )


def test_time_weighted_mae_handles_deviation_sign_crossing():
    reference = make_dataset(
        "REF-ZERO",
        (0.0, 2.0),
        (0.0, 0.0),
    )

    current = make_dataset(
        "CUR-CROSSING",
        (0.0, 2.0),
        (-1.0, 1.0),
    )

    result = compare_batches(
        reference,
        current,
    ).variables["biomass_g_L"]

    assert result.mae == pytest.approx(0.5)

    assert result.rmse == pytest.approx(
        (1.0 / 3.0) ** 0.5
    )

    assert result.signed_bias == pytest.approx(0.0)

    assert result.max_absolute_deviation == pytest.approx(1.0)


def test_rejects_disconnected_paired_points_without_valid_duration():
    reference = make_dataset(
        "REF-GAP",
        (0.0, 1.0, 2.0),
        (0.0, None, 20.0),
    )

    current = make_dataset(
        "CUR-GAP",
        (0.0, 1.0, 2.0),
        (0.0, 10.0, 20.0),
    )

    with pytest.raises(
        BatchComparisonError,
        match="No variables had enough paired valid measurements",
    ):
        compare_batches(reference, current)