"""Run an illustrative next-batch measurement-planning demonstration.

Inputs are synthetic. Measurement options, costs, and thresholds are
illustrative catalogue entries, not validated site specifications.
"""

from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


from biocontrolos.analysis import (
    DeviationRule,
    DiagnosticPattern,
    MeasurementConstraints,
    MeasurementOption,
    assess_diagnostic_patterns,
    compare_batches,
    detect_deviations,
    recommend_measurements,
)
from biocontrolos.data.ingestion import load_fermentation_csv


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


def main() -> None:
    reference = load_fermentation_csv(
        EXAMPLES / "reference_batch.csv",
        column_mapping=COLUMN_MAPPING,
        units=UNITS,
        metadata={"batch_id": "SYNTHETIC-REFERENCE"},
    )

    current = load_fermentation_csv(
        EXAMPLES / "current_batch.csv",
        column_mapping=COLUMN_MAPPING,
        units=UNITS,
        metadata={"batch_id": "SYNTHETIC-CURRENT"},
    )

    comparison = compare_batches(reference, current)

    # Illustrative thresholds only. Dissolved oxygen is deliberately not
    # included here so that the diagnostic assessment marks it unobserved.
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
            "Biomass is below reference while residual substrate is above "
            "reference. This is a descriptive signature, not a cause."
        ),
        expected_directions={
            "biomass_g_L": "negative",
            "substrate_g_L": "positive",
            "dissolved_oxygen": "positive",
        },
        minimum_supporting_variables=2,
    )

    assessment = assess_diagnostic_patterns(
        comparison,
        detection,
        [pattern],
    )

    measurement_catalogue = [
        MeasurementOption(
            measurement_id="do_verification",
            label="Dissolved-oxygen measurement verification",
            description=(
                "Verify dissolved-oxygen measurement availability and "
                "collect a comparable reading in the next batch."
            ),
            measures_variables=("dissolved_oxygen",),
            cost_per_measurement=25.0,
            turnaround_h=0.5,
            available=True,
            contexts=("next_batch",),
        ),
    ]

    constraints = MeasurementConstraints(
        cost_unit="illustrative credits",
        max_total_cost=500.0,
        max_turnaround_h=2.0,
        max_measurement_instances=10,
        context="next_batch",
    )

    result = recommend_measurements(
        assessment,
        measurement_catalogue,
        constraints,
    )

    print("\nTELESTO — Measurement Recommendations")
    print("=" * 78)
    print(f"Reference: {result.reference_batch_id}")
    print(f"Current:   {result.current_batch_id}")
    print(f"Decision:  {result.action}")
    print(f"Context:   {result.context}")
    print(f"Reason:    {result.reason}")

    print("\nUNRESOLVED EVIDENCE TARGETS")
    print("-" * 78)
    if not result.unresolved_targets:
        print("No unresolved targets were identified.")

    for target in result.unresolved_targets:
        print(
            f"{target.hypothesis_id}: "
            f"{target.start_time_h:.2f}–{target.end_time_h:.2f} h"
        )
        print(
            "  Variables: "
            + ", ".join(target.unresolved_variables)
        )

    print("\nRECOMMENDATIONS")
    print("-" * 78)
    if not result.recommendations:
        print("No measurement option selected.")

    for recommendation in result.recommendations:
        print(f"\n{recommendation.label}")
        print(f"  Measurement ID: {recommendation.measurement_id}")
        print(f"  Context:        {recommendation.context}")
        print(
            "  Variables:      "
            + ", ".join(recommendation.target_variables)
        )
        print(
            f"  Instances:      {recommendation.measurement_instances}"
        )
        print(
            f"  Cost:           {recommendation.estimated_total_cost:.2f} "
            f"{recommendation.cost_unit}"
        )
        print(
            f"  Turnaround:     {recommendation.turnaround_h:.2f} h"
        )
        for window in recommendation.target_windows:
            print(
                f"  Target window:  {window.start_time_h:.2f}–"
                f"{window.end_time_h:.2f} h in a comparable next batch"
            )

    print("\nPLAN SUMMARY")
    print("-" * 78)
    print(f"Gap coverage: {result.gap_coverage_fraction:.1%}")
    print(
        f"Estimated total cost: {result.estimated_total_cost:.2f} "
        f"{result.cost_unit}"
    )

    if result.uncovered_targets:
        print("Uncovered evidence targets remain:")
        for target in result.uncovered_targets:
            print(
                f"  {target.hypothesis_id}: "
                f"{', '.join(target.unresolved_variables)}"
            )

    if result.warnings:
        print("\nWARNINGS")
        for warning in result.warnings:
            print(f"  [{warning.code}] {warning.message}")

    print("\n" + "=" * 78)
    print("PASS: Measurement planning completed.")
    print(
        "NOTE: Synthetic data and illustrative catalogue values; "
        "not validated process recommendations."
    )
    print(result.interpretation_note)


if __name__ == "__main__":
    main()
