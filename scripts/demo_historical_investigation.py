"""Run the complete synthetic historical-batch investigation workflow.

All thresholds and measurement catalogue values in this example are
illustrative. The input CSV files are synthetic demonstration data.
"""

from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from biocontrolos.reporting import generate_investigation_report

from biocontrolos.analysis import (
    DeviationRule,
    DiagnosticPattern,
    MeasurementConstraints,
    MeasurementOption,
)
from biocontrolos.workflows import (
    HistoricalInvestigationConfig,
    run_historical_investigation,
)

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


def build_config() -> HistoricalInvestigationConfig:
    """Build a fully explicit, synthetic-data demonstration configuration."""

    return HistoricalInvestigationConfig(
        reference_csv=EXAMPLES / "reference_batch.csv",
        current_csv=EXAMPLES / "current_batch.csv",
        reference_column_mapping=COLUMN_MAPPING,
        current_column_mapping=COLUMN_MAPPING,
        reference_units=UNITS,
        current_units=UNITS,
        reference_metadata={"batch_id": "SYNTHETIC-REFERENCE"},
        current_metadata={"batch_id": "SYNTHETIC-CURRENT"},
        deviation_rules={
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
        diagnostic_patterns=(
            DiagnosticPattern(
                pattern_id="lower_biomass_higher_substrate",
                title="Lower biomass with higher residual substrate",
                description=(
                    "Biomass is below reference while residual substrate is "
                    "above reference. This is an observational signature."
                ),
                expected_directions={
                    "biomass_g_L": "negative",
                    "substrate_g_L": "positive",
                    "dissolved_oxygen": "positive",
                },
                minimum_supporting_variables=2,
            ),
        ),
        measurement_options=(
            MeasurementOption(
                measurement_id="do_verification",
                label="Dissolved-oxygen measurement verification",
                description=(
                    "Verify the dissolved-oxygen measurement method and "
                    "collect a comparable reading in a future batch."
                ),
                measures_variables=("dissolved_oxygen",),
                cost_per_measurement=25.0,
                turnaround_h=0.5,
                available=True,
                contexts=("next_batch",),
            ),
        ),
        measurement_constraints=MeasurementConstraints(
            cost_unit="illustrative credits",
            max_total_cost=500.0,
            max_turnaround_h=2.0,
            max_measurement_instances=10,
            context="next_batch",
        ),
    )


def main() -> None:
    config = build_config()
    result = run_historical_investigation(config)

    report_paths = generate_investigation_report(
        result=result,
        config=config,
        output_directory=PROJECT_ROOT / "reports",
        report_name="synthetic_batch_investigation",
    )

    print("\nTELESTO — Historical Batch Investigation")
    print("=" * 82)
    print(f"Reference: {result.comparison.reference_batch_id}")
    print(f"Current:   {result.comparison.current_batch_id}")
    print(
        f"Shared time interval: {result.comparison.overlap_start_h:.2f}–"
        f"{result.comparison.overlap_end_h:.2f} h"
    )

    print("\nSTAGE 1 — INGESTION")
    print("-" * 82)
    print(f"Reference rows: {result.reference_dataset.row_count}")
    print(f"Current rows:   {result.current_dataset.row_count}")
    print(
        "Variables loaded: "
        + ", ".join(result.current_dataset.variable_names)
    )

    print("\nSTAGE 2 — BATCH COMPARISON")
    print("-" * 82)
    for variable, metrics in result.comparison.variables.items():
        print(
            f"{variable}: MAE={metrics.mae:.4f} {metrics.unit}; "
            f"RMSE={metrics.rmse:.4f} {metrics.unit}; "
            f"coverage={metrics.coverage_fraction:.1%}"
        )

    print("\nSTAGE 3 — DEVIATION DETECTION")
    print("-" * 82)
    if not result.deviation_detection.events:
        print("No configured threshold-exceedance events were detected.")

    for event in result.deviation_detection.events:
        print(
            f"{event.variable} ({event.direction}): "
            f"{event.start_time_h:.2f}–{event.end_time_h:.2f} h; "
            f"peak={event.peak_deviation:.3f} {event.unit}"
        )

    print("\nSTAGE 4 — DIAGNOSTIC PATTERN ASSESSMENT")
    print("-" * 82)
    if not result.diagnostic_assessment.hypotheses:
        print("No configured pattern window met the support requirement.")

    for hypothesis in result.diagnostic_assessment.hypotheses:
        print(
            f"{hypothesis.title}: {hypothesis.start_time_h:.2f}–"
            f"{hypothesis.end_time_h:.2f} h"
        )
        print(
            "  Supporting: "
            + (", ".join(hypothesis.supporting_variables) or "None")
        )
        print(
            "  Unobserved: "
            + (", ".join(hypothesis.unobserved_variables) or "None")
        )
        print(f"  Data coverage: {hypothesis.data_coverage_fraction:.1%}")
        print(f"  Interpretation: {hypothesis.interpretation_note}")

    print("\nSTAGE 5 — MEASUREMENT PLANNING")
    print("-" * 82)
    plan = result.measurement_plan
    print(f"Decision: {plan.action}")
    print(f"Context:  {plan.context}")
    print(f"Reason:   {plan.reason}")

    for recommendation in plan.recommendations:
        print(
            f"  {recommendation.label}: "
            f"{', '.join(recommendation.target_variables)}; "
            f"estimated cost={recommendation.estimated_total_cost:.2f} "
            f"{recommendation.cost_unit}"
        )

    print(f"Gap coverage: {plan.gap_coverage_fraction:.1%}")

    print("\nCROSS-STAGE WARNINGS")
    print("-" * 82)
    if not result.warnings:
        print("No warnings emitted.")

    for warning in result.warnings:
        print(f"[{warning.stage}:{warning.code}] {warning.message}")

    print("\nSTAGE 6 — REPORT GENERATION")
    print("-" * 82)
    for path in report_paths:
        print(f"Generated: {path}")

    print("\n" + "=" * 82)
    print("PASS: Historical investigation workflow completed.")
    print(
        "NOTE: This run uses synthetic data and illustrative thresholds and "
        "catalogue values. It is not industrial validation, a causal diagnosis, "
        "or an instruction to collect samples or change process settings."
    )


if __name__ == "__main__":
    main()