import pytest

from biocontrolos.analysis import (
    DeviationDetectionError,
    DeviationRule,
    compare_batches,
    detect_deviations,
)

from biocontrolos.data.ingestion import FermentationDataset


def make_comparison(
    batch_id: str,
    times: tuple[float, ...],
    reference_values: tuple[float | None, ...],
    current_values: tuple[float | None, ...],
):
    """Build a deterministic reference/current batch comparison."""

    reference = FermentationDataset(
        time_h=times,
        measurements={
            "biomass_g_L": reference_values,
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
            "batch_id": f"REF-{batch_id}",
        },
        source_path=f"memory://REF-{batch_id}",
        warnings=(),
    )

    current = FermentationDataset(
        time_h=times,
        measurements={
            "biomass_g_L": current_values,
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
            "batch_id": f"CUR-{batch_id}",
        },
        source_path=f"memory://CUR-{batch_id}",
        warnings=(),
    )

    return compare_batches(reference, current)


def test_detects_positive_deviation_episode():
    comparison = make_comparison(
        "POSITIVE",
        (0.0, 1.0, 2.0, 3.0, 4.0),
        (0.0, 0.0, 0.0, 0.0, 0.0),
        (0.0, 2.0, 2.0, 0.0, 0.0),
    )

    result = detect_deviations(
        comparison,
        {
            "biomass_g_L": DeviationRule(
                absolute_threshold=1.0,
                minimum_duration_h=1.0,
                direction="positive",
            ),
        },
    )

    assert result.reference_batch_id == "REF-POSITIVE"
    assert result.current_batch_id == "CUR-POSITIVE"

    assert len(result.events) == 1

    event = result.events[0]

    assert event.variable == "biomass_g_L"
    assert event.direction == "positive"
    assert event.unit == "g/L"

    assert event.threshold == pytest.approx(1.0)

    assert event.start_time_h == pytest.approx(0.5)
    assert event.end_time_h == pytest.approx(2.5)
    assert event.duration_h == pytest.approx(2.0)

    assert event.peak_deviation == pytest.approx(2.0)
    assert event.peak_absolute_deviation == pytest.approx(2.0)

    assert event.supporting_intervals == 3


def test_detects_negative_deviation_episode():
    comparison = make_comparison(
        "NEGATIVE",
        (0.0, 1.0, 2.0, 3.0, 4.0),
        (0.0, 0.0, 0.0, 0.0, 0.0),
        (0.0, -2.0, -2.0, 0.0, 0.0),
    )

    result = detect_deviations(
        comparison,
        {
            "biomass_g_L": DeviationRule(
                absolute_threshold=1.0,
                minimum_duration_h=1.0,
                direction="negative",
            ),
        },
    )

    assert len(result.events) == 1

    event = result.events[0]

    assert event.direction == "negative"
    assert event.start_time_h == pytest.approx(0.5)
    assert event.end_time_h == pytest.approx(2.5)
    assert event.duration_h == pytest.approx(2.0)

    assert event.peak_deviation == pytest.approx(-2.0)
    assert event.peak_absolute_deviation == pytest.approx(2.0)


def test_separates_two_events_with_a_below_threshold_gap():
    comparison = make_comparison(
        "SPLIT",
        (0.0, 1.0, 2.0, 3.0, 4.0),
        (0.0, 0.0, 0.0, 0.0, 0.0),
        (0.0, 2.0, 0.0, 2.0, 0.0),
    )

    result = detect_deviations(
        comparison,
        {
            "biomass_g_L": DeviationRule(
                absolute_threshold=1.0,
                minimum_duration_h=0.5,
                direction="positive",
            ),
        },
    )

    assert len(result.events) == 2

    first, second = result.events

    assert first.start_time_h == pytest.approx(0.5)
    assert first.end_time_h == pytest.approx(1.5)

    assert second.start_time_h == pytest.approx(2.5)
    assert second.end_time_h == pytest.approx(3.5)

    assert first.end_time_h < second.start_time_h


def test_minimum_duration_filters_short_events():
    comparison = make_comparison(
        "DURATION",
        (0.0, 1.0, 2.0),
        (0.0, 0.0, 0.0),
        (0.0, 2.0, 0.0),
    )

    rejected = detect_deviations(
        comparison,
        {
            "biomass_g_L": DeviationRule(
                absolute_threshold=1.0,
                minimum_duration_h=1.1,
            ),
        },
    )

    accepted = detect_deviations(
        comparison,
        {
            "biomass_g_L": DeviationRule(
                absolute_threshold=1.0,
                minimum_duration_h=0.9,
            ),
        },
    )

    assert len(rejected.events) == 0
    assert len(accepted.events) == 1

    assert accepted.events[0].duration_h == pytest.approx(1.0)


def test_missing_data_gap_does_not_join_deviation_events():
    comparison = make_comparison(
        "MISSING-GAP",
        (0.0, 1.0, 2.0, 3.0, 4.0),
        (0.0, 0.0, None, 0.0, 0.0),
        (0.0, 3.0, 0.0, 3.0, 0.0),
    )

    biomass = comparison.variables["biomass_g_L"]

    assert biomass.valid_intervals == (
        (0.0, 1.0),
        (3.0, 4.0),
    )

    result = detect_deviations(
        comparison,
        {
            "biomass_g_L": DeviationRule(
                absolute_threshold=1.0,
                minimum_duration_h=0.1,
                direction="positive",
            ),
        },
    )

    assert len(result.events) == 2

    first, second = result.events

    assert first.start_time_h == pytest.approx(1.0 / 3.0)
    assert first.end_time_h == pytest.approx(1.0)

    assert second.start_time_h == pytest.approx(3.0)
    assert second.end_time_h == pytest.approx(3.0 + 2.0 / 3.0)

    assert first.end_time_h < second.start_time_h

    assert any(
        warning.code == "incomplete_comparison_coverage"
        for warning in result.warnings
    )


def test_direction_rule_ignores_opposite_direction():
    comparison = make_comparison(
        "DIRECTION",
        (0.0, 1.0, 2.0),
        (0.0, 0.0, 0.0),
        (0.0, -3.0, -3.0),
    )

    result = detect_deviations(
        comparison,
        {
            "biomass_g_L": DeviationRule(
                absolute_threshold=1.0,
                minimum_duration_h=0.0,
                direction="positive",
            ),
        },
    )

    assert len(result.events) == 0


def test_values_exactly_at_threshold_do_not_trigger_events():
    comparison = make_comparison(
        "AT-THRESHOLD",
        (0.0, 1.0, 2.0),
        (0.0, 0.0, 0.0),
        (1.0, 1.0, 1.0),
    )

    result = detect_deviations(
        comparison,
        {
            "biomass_g_L": DeviationRule(
                absolute_threshold=1.0,
                minimum_duration_h=0.0,
                direction="both",
            ),
        },
    )

    assert len(result.events) == 0


def test_rejects_empty_rule_mapping():
    comparison = make_comparison(
        "EMPTY-RULE",
        (0.0, 1.0),
        (0.0, 0.0),
        (0.0, 2.0),
    )

    with pytest.raises(
        DeviationDetectionError,
        match="at least one",
    ):
        detect_deviations(comparison, {})


def test_rejects_unknown_variable_rule():
    comparison = make_comparison(
        "UNKNOWN",
        (0.0, 1.0),
        (0.0, 0.0),
        (0.0, 2.0),
    )

    with pytest.raises(
        DeviationDetectionError,
        match="absent from the comparison",
    ):
        detect_deviations(
            comparison,
            {
                "unknown_variable": DeviationRule(
                    absolute_threshold=1.0,
                    minimum_duration_h=0.0,
                ),
            },
        )


def test_rejects_non_positive_threshold():
    comparison = make_comparison(
        "BAD-THRESHOLD",
        (0.0, 1.0),
        (0.0, 0.0),
        (0.0, 2.0),
    )

    with pytest.raises(
        DeviationDetectionError,
        match="finite positive",
    ):
        detect_deviations(
            comparison,
            {
                "biomass_g_L": DeviationRule(
                    absolute_threshold=0.0,
                    minimum_duration_h=0.0,
                ),
            },
        )


def test_rejects_negative_minimum_duration():
    comparison = make_comparison(
        "BAD-DURATION",
        (0.0, 1.0),
        (0.0, 0.0),
        (0.0, 2.0),
    )

    with pytest.raises(
        DeviationDetectionError,
        match="non-negative",
    ):
        detect_deviations(
            comparison,
            {
                "biomass_g_L": DeviationRule(
                    absolute_threshold=1.0,
                    minimum_duration_h=-1.0,
                ),
            },
        )