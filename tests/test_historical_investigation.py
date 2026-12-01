"""Integration tests for the complete historical investigation workflow."""

import csv
from pathlib import Path

import pytest

from biocontrolos.analysis import (
    DeviationRule,
    DiagnosticPattern,
    MeasurementConstraints,
    MeasurementOption,
)
from biocontrolos.workflows import (
    HistoricalInvestigationConfig,
    HistoricalInvestigationError,
    run_historical_investigation,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = PROJECT_ROOT / "examples" / "fermentation"

COLUMN_MAPPING = {
    "time_h": "Time (h)",
    "biomass_g_L": "Biomass (g/L)",
    "substrate_g_L": "Glucose (g/L)",
    "product_g_L": "Penicillin (g/L)",
    "pH": "pH",
    "temperature_C": "Temperature (C)",
    "dissolved_oxygen": "Dissolved Oxygen (%)",
}

UNITS = {
    "time_h": "h",
    "biomass_g_L": "g/L",
    "substrate_g_L": "g/L",
    "product_g_L": "g/L",
    "pH": "dimensionless",
    "temperature_C": "degC",
    "dissolved_oxygen": "% saturation",
}


def make_config(**overrides) -> HistoricalInvestigationConfig:
    values = {
        "reference_csv": EXAMPLES / "reference_batch.csv",
        "current_csv": EXAMPLES / "current_batch.csv",
        "reference_column_mapping": COLUMN_MAPPING,
        "current_column_mapping": COLUMN_MAPPING,
        "reference_units": UNITS,
        "current_units": UNITS,
        "reference_metadata": {"batch_id": "TEST-REFERENCE"},
        "current_metadata": {"batch_id": "TEST-CURRENT"},
        "deviation_rules": {
            "biomass_g_L": DeviationRule(0.2, 0.0, "negative"),
            "substrate_g_L": DeviationRule(0.5, 0.0, "positive"),
        },
        "diagnostic_patterns": (
            DiagnosticPattern(
                pattern_id="low_biomass_high_substrate",
                title="Lower biomass with higher residual substrate",
                description="Illustrative co-occurring trajectory deviations.",
                expected_directions={
                    "biomass_g_L": "negative",
                    "substrate_g_L": "positive",
                    "dissolved_oxygen": "positive",
                },
                minimum_supporting_variables=2,
            ),
        ),
        "measurement_options": (
            MeasurementOption(
                measurement_id="do_check",
                label="Dissolved-oxygen verification",
                description="Illustrative follow-up measurement.",
                measures_variables=("dissolved_oxygen",),
                cost_per_measurement=25.0,
                turnaround_h=0.5,
                available=True,
                contexts=("next_batch",),
            ),
        ),
        "measurement_constraints": MeasurementConstraints(
            cost_unit="test credits",
            max_total_cost=100.0,
            max_turnaround_h=1.0,
            max_measurement_instances=5,
            context="next_batch",
        ),
    }
    values.update(overrides)
    return HistoricalInvestigationConfig(**values)


def test_runs_all_five_stages_and_returns_intermediate_results():
    result = run_historical_investigation(make_config())

    assert result.comparison.reference_batch_id == "TEST-REFERENCE"
    assert result.comparison.current_batch_id == "TEST-CURRENT"
    assert result.reference_dataset.row_count > 1
    assert result.current_dataset.row_count > 1
    assert result.comparison.variables
    assert result.deviation_detection.events
    assert result.diagnostic_assessment.hypotheses
    assert result.measurement_plan.action == "MEASURE"
    assert result.measurement_plan.gap_coverage_fraction == pytest.approx(1.0)
    assert result.has_warnings
    assert any(
        warning.stage == "diagnostic_assessment"
        and warning.code == "missing_deviation_rule"
        for warning in result.warnings
    )


def test_preserves_ingestion_warnings_in_cross_stage_warning_list(tmp_path):
    source = EXAMPLES / "reference_batch.csv"
    altered = tmp_path / "reference_with_extra_column.csv"

    with source.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.reader(handle))
    rows[0].append("Operator Note")
    for row in rows[1:]:
        row.append("synthetic note")
    with altered.open("w", encoding="utf-8", newline="") as handle:
        csv.writer(handle).writerows(rows)

    config = make_config(
        reference_csv=altered,
        reference_metadata={"batch_id": "WARN-REFERENCE"},
    )
    result = run_historical_investigation(config)

    assert any(
        warning.stage == "reference_ingestion"
        and warning.code == "unmapped_column"
        and warning.source_column == "Operator Note"
        for warning in result.warnings
    )


def test_forwards_explicit_escalation_to_measurement_planner():
    result = run_historical_investigation(make_config(
        escalation_required=True,
        escalation_reason="Synthetic test escalation.",
    ))

    assert result.measurement_plan.action == "ESCALATE"
    assert result.measurement_plan.reason == "Synthetic test escalation."
    assert not result.measurement_plan.recommendations


def test_waits_when_no_configured_pattern_is_detected():
    result = run_historical_investigation(make_config(
        deviation_rules={
            "biomass_g_L": DeviationRule(1000.0, 0.0, "negative"),
            "substrate_g_L": DeviationRule(1000.0, 0.0, "positive"),
        },
        measurement_options=(),
    ))

    assert not result.diagnostic_assessment.hypotheses
    assert result.measurement_plan.action == "WAIT"
    assert not result.measurement_plan.recommendations


def test_rejects_non_config_input_before_reading_files():
    with pytest.raises(HistoricalInvestigationError, match="config must be"):
        run_historical_investigation({})  # type: ignore[arg-type]


def test_supports_different_column_mappings_for_reference_and_current(tmp_path):
    reference_path = tmp_path / "reference.csv"
    current_path = tmp_path / "current.csv"

    reference_path.write_text(
        "Elapsed,Cells,Sugar\n0,1.0,8.0\n1,1.5,7.0\n2,2.0,6.0\n",
        encoding="utf-8",
    )
    current_path.write_text(
        "Time,Cell concentration,Glucose residual\n"
        "0,1.0,8.0\n1,1.2,7.5\n2,1.4,7.0\n",
        encoding="utf-8",
    )

    mapping_ref = {
        "time_h": "Elapsed",
        "biomass_g_L": "Cells",
        "substrate_g_L": "Sugar",
    }
    mapping_cur = {
        "time_h": "Time",
        "biomass_g_L": "Cell concentration",
        "substrate_g_L": "Glucose residual",
    }
    units = {"time_h": "h", "biomass_g_L": "g/L", "substrate_g_L": "g/L"}
    config = make_config(
        reference_csv=reference_path,
        current_csv=current_path,
        reference_column_mapping=mapping_ref,
        current_column_mapping=mapping_cur,
        reference_units=units,
        current_units=units,
        reference_metadata={"batch_id": "CUSTOM-REF"},
        current_metadata={"batch_id": "CUSTOM-CURRENT"},
        deviation_rules={
            "biomass_g_L": DeviationRule(0.1, 0.0, "negative"),
            "substrate_g_L": DeviationRule(0.1, 0.0, "positive"),
        },
        diagnostic_patterns=(
            DiagnosticPattern(
                pattern_id="custom_pattern",
                title="Custom pattern",
                description="Different source headers map to common variables.",
                expected_directions={
                    "biomass_g_L": "negative",
                    "substrate_g_L": "positive",
                },
                minimum_supporting_variables=2,
            ),
        ),
        measurement_options=(),
    )

    result = run_historical_investigation(config)

    assert result.comparison.reference_batch_id == "CUSTOM-REF"
    assert result.comparison.current_batch_id == "CUSTOM-CURRENT"
    assert set(result.comparison.variables) == {"biomass_g_L", "substrate_g_L"}
    assert result.diagnostic_assessment.hypotheses
