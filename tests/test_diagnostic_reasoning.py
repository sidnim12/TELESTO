from dataclasses import replace
from pathlib import Path

import pytest

from biocontrolos.analysis import (
    DiagnosticPattern,
    DiagnosticReasoningError,
    DeviationRule,
    assess_diagnostic_patterns,
    compare_batches,
    detect_deviations,
)

from biocontrolos.data.ingestion import (
    FermentationDataset,
    load_fermentation_csv,
)


def make_comparison(
    batch_id: str,
    times: tuple[float, ...],
    current_values: dict[str, tuple[float | None, ...]],
    reference_values: dict[str, tuple[float | None, ...]] | None = None,
):
    """Build a deterministic multi-variable batch comparison."""

    reference_values = reference_values or {}

    units = {
        "biomass_g_L": "g/L",
        "substrate_g_L": "g/L",
        "product_g_L": "g/L",
        "dissolved_oxygen": "% saturation",
        "pH": "1",
        "temperature_C": "degC",
    }

    reference_measurements = {}
    current_measurements = {}

    for variable, values in current_values.items():
        reference_measurements[variable] = reference_values.get(
            variable,
            tuple(0.0 for _ in times),
        )
        current_measurements[variable] = values

    reference = FermentationDataset(
        time_h=times,
        measurements=reference_measurements,
        units={
            variable: units[variable]
            for variable in reference_measurements
        },
        source_units={
            variable: units[variable]
            for variable in reference_measurements
        },
        source_columns={
            variable: variable
            for variable in reference_measurements
        },
        metadata={
            "batch_id": f"REF-{batch_id}",
        },
        source_path=f"memory://REF-{batch_id}",
        warnings=(),
    )

    current = FermentationDataset(
        time_h=times,
        measurements=current_measurements,
        units={
            variable: units[variable]
            for variable in current_measurements
        },
        source_units={
            variable: units[variable]
            for variable in current_measurements
        },
        source_columns={
            variable: variable
            for variable in current_measurements
        },
        metadata={
            "batch_id": f"CUR-{batch_id}",
        },
        source_path=f"memory://CUR-{batch_id}",
        warnings=(),
    )

    return compare_batches(reference, current)


def make_pattern(
    expected_directions=None,
    minimum_supporting_variables=2,
):
    """Create an illustrative descriptive pattern."""

    if expected_directions is None:
        expected_directions = {
            "biomass_g_L": "negative",
            "substrate_g_L": "positive",
            "dissolved_oxygen": "positive",
        }

    return DiagnosticPattern(
        pattern_id="growth_substrate_signature",
        title="Lower biomass with elevated residual substrate",
        description=(
            "The current batch shows biomass below its reference "
            "while residual substrate is above its reference. "
            "This is an observational signature, not a confirmed cause."
        ),
        expected_directions=expected_directions,
        minimum_supporting_variables=minimum_supporting_variables,
    )


def make_rules(
    include_oxygen=True,
):
    """Create illustrative thresholds for synthetic test data."""

    rules = {
        "biomass_g_L": DeviationRule(
            absolute_threshold=1.0,
            minimum_duration_h=0.1,
            direction="both",
        ),
        "substrate_g_L": DeviationRule(
            absolute_threshold=1.0,
            minimum_duration_h=0.1,
            direction="both",
        ),
    }

    if include_oxygen:
        rules["dissolved_oxygen"] = DeviationRule(
            absolute_threshold=1.0,
            minimum_duration_h=0.1,
            direction="both",
        )

    return rules


def make_supporting_comparison(
    batch_id="SUPPORT",
    oxygen_values=(0.0, 0.0, 0.0, 0.0, 0.0),
):
    """Build a comparison with biomass and substrate support."""

    return make_comparison(
        batch_id=batch_id,
        times=(0.0, 1.0, 2.0, 3.0, 4.0),
        current_values={
            "biomass_g_L": (
                0.0, -2.0, -2.0, -2.0, 0.0
            ),
            "substrate_g_L": (
                0.0, 2.0, 2.0, 2.0, 0.0
            ),
            "dissolved_oxygen": oxygen_values,
        },
    )


def test_detects_simultaneous_multi_variable_pattern():
    comparison = make_supporting_comparison()

    detection = detect_deviations(
        comparison,
        make_rules(),
    )

    result = assess_diagnostic_patterns(
        comparison,
        detection,
        [make_pattern()],
    )

    assert result.reference_batch_id == "REF-SUPPORT"
    assert result.current_batch_id == "CUR-SUPPORT"

    assert len(result.hypotheses) == 1

    hypothesis = result.hypotheses[0]

    assert hypothesis.pattern_id == "growth_substrate_signature"

    assert hypothesis.start_time_h == pytest.approx(0.5)
    assert hypothesis.end_time_h == pytest.approx(3.5)
    assert hypothesis.duration_h == pytest.approx(3.0)

    assert hypothesis.supporting_variables == (
        "biomass_g_L",
        "substrate_g_L",
    )

    assert hypothesis.no_qualifying_deviation_variables == (
        "dissolved_oxygen",
    )

    assert hypothesis.contradicting_variables == ()
    assert hypothesis.unobserved_variables == ()

    assert hypothesis.supporting_variable_count == 2
    assert hypothesis.contradicting_variable_count == 0

    assert hypothesis.total_signal_count == 3
    assert hypothesis.observed_signal_count == 3
    assert hypothesis.data_coverage_fraction == pytest.approx(1.0)

    assert "not a confirmed" in hypothesis.interpretation_note


def test_reports_opposite_direction_as_contradicting_evidence():
    comparison = make_supporting_comparison(
        batch_id="CONTRADICT",
        oxygen_values=(0.0, -2.0, -2.0, -2.0, 0.0),
    )

    detection = detect_deviations(
        comparison,
        make_rules(),
    )

    result = assess_diagnostic_patterns(
        comparison,
        detection,
        [make_pattern()],
    )

    assert len(result.hypotheses) == 1

    hypothesis = result.hypotheses[0]

    assert hypothesis.supporting_variable_count == 2

    assert hypothesis.contradicting_variables == (
        "dissolved_oxygen",
    )

    oxygen_evidence = next(
        item
        for item in hypothesis.evidence
        if item.variable == "dissolved_oxygen"
    )

    assert oxygen_evidence.status == "contradicting"
    assert oxygen_evidence.expected_direction == "positive"
    assert oxygen_evidence.observed_direction == "negative"


def test_unanalyzed_variable_is_reported_as_unobserved():
    comparison = make_supporting_comparison(
        batch_id="UNOBSERVED",
    )

    detection = detect_deviations(
        comparison,
        make_rules(include_oxygen=False),
    )

    result = assess_diagnostic_patterns(
        comparison,
        detection,
        [make_pattern()],
    )

    assert len(result.hypotheses) == 1

    hypothesis = result.hypotheses[0]

    assert hypothesis.unobserved_variables == (
        "dissolved_oxygen",
    )

    assert hypothesis.no_qualifying_deviation_variables == ()
    assert hypothesis.data_coverage_fraction == pytest.approx(2 / 3)

    assert any(
        warning.code == "missing_deviation_rule"
        and warning.variable == "dissolved_oxygen"
        for warning in result.warnings
    )


def test_missing_comparison_coverage_is_not_treated_as_no_deviation():
    comparison = make_comparison(
        batch_id="MISSING-OXYGEN",
        times=(0.0, 1.0, 2.0, 3.0, 4.0),
        current_values={
            "biomass_g_L": (
                0.0, -2.0, -2.0, -2.0, 0.0
            ),
            "substrate_g_L": (
                0.0, 2.0, 2.0, 2.0, 0.0
            ),
            "dissolved_oxygen": (
                0.0, 0.0, None, 0.0, 0.0
            ),
        },
        reference_values={
            "dissolved_oxygen": (
                0.0, 0.0, None, 0.0, 0.0
            ),
        },
    )

    detection = detect_deviations(
        comparison,
        make_rules(),
    )

    result = assess_diagnostic_patterns(
        comparison,
        detection,
        [make_pattern()],
    )

    gap_hypotheses = [
        hypothesis
        for hypothesis in result.hypotheses
        if "dissolved_oxygen" in hypothesis.unobserved_variables
    ]

    assert gap_hypotheses

    assert all(
        hypothesis.data_coverage_fraction == pytest.approx(2 / 3)
        for hypothesis in gap_hypotheses
    )


def test_events_that_do_not_overlap_do_not_form_a_pattern():
    comparison = make_comparison(
        batch_id="NO-OVERLAP",
        times=(0.0, 1.0, 2.0, 3.0, 4.0),
        current_values={
            "biomass_g_L": (
                0.0, -2.0, -2.0, 0.0, 0.0
            ),
            "substrate_g_L": (
                0.0, 0.0, 0.0, 2.0, 2.0
            ),
            "dissolved_oxygen": (
                0.0, 0.0, 0.0, 0.0, 0.0
            ),
        },
    )

    detection = detect_deviations(
        comparison,
        make_rules(),
    )

    result = assess_diagnostic_patterns(
        comparison,
        detection,
        [
            make_pattern(
                expected_directions={
                    "biomass_g_L": "negative",
                    "substrate_g_L": "positive",
                }
            )
        ],
    )

    assert result.hypotheses == ()

    assert any(
        warning.code == "pattern_not_detected"
        for warning in result.warnings
    )


def test_rejects_mismatched_batch_identifiers():
    comparison = make_supporting_comparison()

    detection = detect_deviations(
        comparison,
        make_rules(),
    )

    invalid_detection = replace(
        detection,
        current_batch_id="SOME-OTHER-BATCH",
    )

    with pytest.raises(
        DiagnosticReasoningError,
        match="identifiers",
    ):
        assess_diagnostic_patterns(
            comparison,
            invalid_detection,
            [make_pattern()],
        )


def test_rejects_pattern_with_unknown_variable():
    comparison = make_supporting_comparison()

    detection = detect_deviations(
        comparison,
        make_rules(),
    )

    pattern = make_pattern(
        expected_directions={
            "biomass_g_L": "negative",
            "unknown_variable": "positive",
        }
    )

    with pytest.raises(
        DiagnosticReasoningError,
        match="absent from the comparison",
    ):
        assess_diagnostic_patterns(
            comparison,
            detection,
            [pattern],
        )


def test_rejects_duplicate_pattern_identifiers():
    comparison = make_supporting_comparison()

    detection = detect_deviations(
        comparison,
        make_rules(),
    )

    pattern = make_pattern()

    with pytest.raises(
        DiagnosticReasoningError,
        match="Duplicate",
    ):
        assess_diagnostic_patterns(
            comparison,
            detection,
            [pattern, pattern],
        )


def test_requires_at_least_two_signals():
    comparison = make_supporting_comparison()

    detection = detect_deviations(
        comparison,
        make_rules(),
    )

    pattern = make_pattern(
        expected_directions={
            "biomass_g_L": "negative",
        },
        minimum_supporting_variables=1,
    )

    with pytest.raises(
        DiagnosticReasoningError,
        match="at least two",
    ):
        assess_diagnostic_patterns(
            comparison,
            detection,
            [pattern],
        )


def test_rejects_minimum_support_above_signal_count():
    comparison = make_supporting_comparison()

    detection = detect_deviations(
        comparison,
        make_rules(),
    )

    pattern = make_pattern(
        expected_directions={
            "biomass_g_L": "negative",
            "substrate_g_L": "positive",
        },
        minimum_supporting_variables=3,
    )

    with pytest.raises(
        DiagnosticReasoningError,
        match="more supporting variables",
    ):
        assess_diagnostic_patterns(
            comparison,
            detection,
            [pattern],
        )


def test_rejects_invalid_expected_direction():
    comparison = make_supporting_comparison()

    detection = detect_deviations(
        comparison,
        make_rules(),
    )

    pattern = make_pattern(
        expected_directions={
            "biomass_g_L": "up",
            "substrate_g_L": "positive",
        }
    )

    with pytest.raises(
        DiagnosticReasoningError,
        match="Invalid expected direction",
    ):
        assess_diagnostic_patterns(
            comparison,
            detection,
            [pattern],
        )


def test_rejects_empty_pattern_collection():
    comparison = make_supporting_comparison()

    detection = detect_deviations(
        comparison,
        make_rules(),
    )

    with pytest.raises(
        DiagnosticReasoningError,
        match="at least one",
    ):
        assess_diagnostic_patterns(
            comparison,
            detection,
            [],
        )


def test_synthetic_csv_pipeline_produces_diagnostic_pattern():
    root = Path(__file__).resolve().parents[1]
    examples = root / "examples" / "fermentation"

    columns = {
        "time_h": "Time (h)",
        "biomass_g_L": "Biomass (g/L)",
        "substrate_g_L": "Glucose (g/L)",
        "product_g_L": "Penicillin (g/L)",
        "pH": "pH",
        "temperature_C": "Temperature (C)",
        "dissolved_oxygen": "Dissolved Oxygen (%)",
    }

    units = {
        "time_h": "h",
        "biomass_g_L": "g/L",
        "substrate_g_L": "g/L",
        "product_g_L": "g/L",
        "pH": "dimensionless",
        "temperature_C": "degC",
        "dissolved_oxygen": "% saturation",
    }

    reference = load_fermentation_csv(
        examples / "reference_batch.csv",
        columns,
        units,
        metadata={"batch_id": "REFERENCE"},
    )

    current = load_fermentation_csv(
        examples / "current_batch.csv",
        columns,
        units,
        metadata={"batch_id": "CURRENT"},
    )

    comparison = compare_batches(reference, current)

    detection = detect_deviations(
        comparison,
        {
            "biomass_g_L": DeviationRule(
                absolute_threshold=0.2,
                minimum_duration_h=0.0,
                direction="negative",
            ),
            "substrate_g_L": DeviationRule(
                absolute_threshold=0.5,
                minimum_duration_h=0.0,
                direction="positive",
            ),
        },
    )

    pattern = DiagnosticPattern(
        pattern_id="lower_biomass_higher_substrate",
        title="Lower biomass with higher residual substrate",
        description=(
            "The synthetic current batch shows biomass below "
            "reference while substrate is above reference."
        ),
        expected_directions={
            "biomass_g_L": "negative",
            "substrate_g_L": "positive",
        },
        minimum_supporting_variables=2,
    )

    result = assess_diagnostic_patterns(
        comparison,
        detection,
        [pattern],
    )

    assert len(result.hypotheses) >= 1

    for hypothesis in result.hypotheses:
        assert hypothesis.supporting_variable_count == 2
        assert hypothesis.data_coverage_fraction == pytest.approx(1.0)