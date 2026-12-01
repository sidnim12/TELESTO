import pytest

from biocontrolos.analysis import (
    DataQualityError,
    profile_dataset_quality,
)
from biocontrolos.data.ingestion import (
    FermentationDataset,
    ValidationIssue,
)


def make_dataset(
    times=(0.0, 1.0, 2.0, 3.0),
    measurements=None,
    units=None,
    warnings=(),
):
    """Create a valid in-memory dataset for deterministic tests."""

    times = tuple(times)

    if measurements is None:
        measurements = {
            "biomass_g_L": tuple(
                float(index + 1)
                for index in range(len(times))
            ),
        }

    if units is None:
        units = {
            variable: "g/L"
            for variable in measurements
        }

    return FermentationDataset(
        time_h=times,
        measurements=measurements,
        units=units,
        source_units=units,
        source_columns={
            variable: variable
            for variable in measurements
        },
        metadata={"batch_id": "QUALITY-TEST"},
        source_path="memory://quality-test",
        warnings=tuple(warnings),
    )


def test_profiles_missingness_and_measurement_completeness():
    dataset = make_dataset(
        times=(0.0, 1.0, 2.0, 4.0, 5.0),
        measurements={
            "biomass_g_L": (1.0, None, None, 4.0, 0.0),
            "substrate_g_L": (5.0, 4.0, None, 2.0, 1.0),
        },
    )

    result = profile_dataset_quality(dataset)

    assert result.batch_id == "QUALITY-TEST"
    assert result.row_count == 5
    assert result.variable_count == 2
    assert result.duration_h == pytest.approx(5.0)

    assert result.total_measurement_cells == 10
    assert result.observed_measurement_cells == 7
    assert result.missing_measurement_cells == 3
    assert result.measurement_completeness_fraction == pytest.approx(0.7)

    assert result.rows_with_missing_measurements == 2
    assert result.row_missingness_fraction == pytest.approx(0.4)

    biomass = result.variable_profiles["biomass_g_L"]

    assert biomass.observed_count == 3
    assert biomass.missing_count == 2
    assert biomass.missing_fraction == pytest.approx(0.4)
    assert biomass.zero_count == 1
    assert biomass.min_value == pytest.approx(0.0)
    assert biomass.max_value == pytest.approx(4.0)
    assert biomass.mean_value == pytest.approx(5.0 / 3.0)
    assert biomass.median_value == pytest.approx(1.0)

    assert len(biomass.missing_runs) == 1
    assert biomass.missing_runs[0].start_index == 1
    assert biomass.missing_runs[0].end_index == 2
    assert biomass.missing_runs[0].start_time_h == 1.0
    assert biomass.missing_runs[0].end_time_h == 2.0
    assert biomass.missing_runs[0].missing_count == 2


def test_profiles_sampling_intervals_without_applying_a_threshold():
    dataset = make_dataset(
        times=(0.0, 1.0, 2.0, 4.0, 5.0),
    )

    result = profile_dataset_quality(dataset)

    sampling = result.sampling

    assert sampling.interval_count == 4
    assert sampling.min_interval_h == pytest.approx(1.0)
    assert sampling.median_interval_h == pytest.approx(1.0)
    assert sampling.mean_interval_h == pytest.approx(1.25)
    assert sampling.max_interval_h == pytest.approx(2.0)

    assert sampling.maximum_gap_threshold_h is None
    assert sampling.gaps_exceeding_threshold == ()


def test_flags_only_gaps_strictly_above_configured_threshold():
    dataset = make_dataset(
        times=(0.0, 1.0, 2.0, 4.0, 5.0),
    )

    result = profile_dataset_quality(
        dataset,
        maximum_gap_h=1.5,
    )

    gaps = result.sampling.gaps_exceeding_threshold

    assert len(gaps) == 1
    assert gaps[0].start_time_h == 2.0
    assert gaps[0].end_time_h == 4.0
    assert gaps[0].duration_h == 2.0

    assert any(
        finding.code == "time_gap_exceeds_threshold"
        for finding in result.findings
    )


def test_gap_equal_to_threshold_is_not_flagged():
    dataset = make_dataset(
        times=(0.0, 1.5, 3.0),
    )

    result = profile_dataset_quality(
        dataset,
        maximum_gap_h=1.5,
    )

    assert result.sampling.gaps_exceeding_threshold == ()


def test_missing_runs_are_reported_separately():
    dataset = make_dataset(
        times=(0.0, 1.0, 2.0, 3.0, 4.0, 5.0),
        measurements={
            "biomass_g_L": (
                None,
                1.0,
                None,
                None,
                4.0,
                None,
            ),
        },
    )

    result = profile_dataset_quality(dataset)
    runs = result.variable_profiles["biomass_g_L"].missing_runs

    assert len(runs) == 3

    assert (runs[0].start_index, runs[0].end_index) == (0, 0)
    assert (runs[1].start_index, runs[1].end_index) == (2, 3)
    assert (runs[2].start_index, runs[2].end_index) == (5, 5)


def test_all_missing_variable_has_no_descriptive_value_statistics():
    dataset = make_dataset(
        measurements={
            "biomass_g_L": (None, None, None, None),
        },
    )

    result = profile_dataset_quality(dataset)
    profile = result.variable_profiles["biomass_g_L"]

    assert profile.observed_count == 0
    assert profile.missing_count == 4
    assert profile.missing_fraction == 1.0

    assert profile.min_value is None
    assert profile.max_value is None
    assert profile.mean_value is None
    assert profile.median_value is None
    assert profile.population_std is None

    assert any(
        finding.code == "all_measurements_missing"
        for finding in result.findings
    )


def test_complete_dataset_has_no_missingness_findings():
    dataset = make_dataset()

    result = profile_dataset_quality(dataset)

    assert result.measurement_completeness_fraction == 1.0
    assert result.rows_with_missing_measurements == 0
    assert result.findings == ()


def test_exact_zero_values_are_counted_not_treated_as_missing():
    dataset = make_dataset(
        measurements={
            "biomass_g_L": (0.0, 0.0, 1.0, None),
        },
    )

    result = profile_dataset_quality(dataset)
    profile = result.variable_profiles["biomass_g_L"]

    assert profile.zero_count == 2
    assert profile.observed_count == 3
    assert profile.missing_count == 1


def test_single_time_point_has_no_sampling_intervals():
    dataset = make_dataset(
        times=(2.5,),
        measurements={
            "biomass_g_L": (3.0,),
        },
    )

    result = profile_dataset_quality(dataset)

    assert result.row_count == 1
    assert result.duration_h == 0.0
    assert result.sampling.interval_count == 0
    assert result.sampling.min_interval_h is None
    assert result.sampling.median_interval_h is None
    assert result.sampling.mean_interval_h is None
    assert result.sampling.max_interval_h is None


def test_preserves_original_ingestion_warnings():
    issue = ValidationIssue(
        severity="warning",
        code="missing_measurements",
        message="One measurement was missing.",
        column="Biomass",
    )

    dataset = make_dataset(warnings=(issue,))

    result = profile_dataset_quality(dataset)

    assert result.ingestion_warnings == (issue,)


def test_rejects_empty_time_series():
    dataset = make_dataset(
        times=(),
        measurements={"biomass_g_L": ()},
    )

    with pytest.raises(DataQualityError, match="at least one time point"):
        profile_dataset_quality(dataset)


def test_rejects_non_increasing_time_values():
    dataset = make_dataset(
        times=(0.0, 1.0, 1.0, 2.0),
    )

    with pytest.raises(DataQualityError, match="strictly increasing"):
        profile_dataset_quality(dataset)


def test_rejects_non_finite_time_values():
    dataset = make_dataset(
        times=(0.0, float("nan"), 2.0, 3.0),
    )

    with pytest.raises(DataQualityError, match="not finite"):
        profile_dataset_quality(dataset)


def test_rejects_non_finite_measurements():
    dataset = make_dataset(
        measurements={
            "biomass_g_L": (1.0, 2.0, float("inf"), 4.0),
        },
    )

    with pytest.raises(DataQualityError, match="not finite"):
        profile_dataset_quality(dataset)


def test_rejects_measurement_length_mismatch():
    dataset = make_dataset(
        measurements={
            "biomass_g_L": (1.0, 2.0),
        },
    )

    with pytest.raises(DataQualityError, match="but the dataset has"):
        profile_dataset_quality(dataset)


def test_rejects_missing_unit_metadata():
    dataset = make_dataset(
        measurements={
            "biomass_g_L": (1.0, 2.0, 3.0, 4.0),
        },
        units={},
    )

    with pytest.raises(DataQualityError, match="Unit metadata is missing"):
        profile_dataset_quality(dataset)


def test_rejects_dataset_without_process_variables():
    dataset = make_dataset(
        measurements={},
        units={},
    )

    with pytest.raises(DataQualityError, match="at least one process variable"):
        profile_dataset_quality(dataset)


@pytest.mark.parametrize(
    "threshold",
    [
        0.0,
        -1.0,
        float("nan"),
        float("inf"),
        True,
        "invalid",
    ],
)
def test_rejects_invalid_maximum_gap_threshold(threshold):
    dataset = make_dataset()

    with pytest.raises(DataQualityError, match="maximum_gap_h"):
        profile_dataset_quality(
            dataset,
            maximum_gap_h=threshold,
        )


def test_rejects_non_dataset_input():
    with pytest.raises(DataQualityError, match="FermentationDataset"):
        profile_dataset_quality(None)