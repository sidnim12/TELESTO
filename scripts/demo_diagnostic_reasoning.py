"""Run a reproducible end-to-end diagnostic reasoning demonstration.

The input data is synthetic. Thresholds and the diagnostic pattern are
illustrative and must not be treated as validated process specifications.
"""

from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


from biocontrolos.analysis import (
    DeviationRule,
    DiagnosticPattern,
    assess_diagnostic_patterns,
    compare_batches,
    detect_deviations,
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
    """Load, compare, detect, and assess synthetic batches."""

    reference = load_fermentation_csv(
        EXAMPLES / "reference_batch.csv",
        column_mapping=COLUMN_MAPPING,
        units=UNITS,
        metadata={
            "batch_id": "SYNTHETIC-REFERENCE",
        },
    )

    current = load_fermentation_csv(
        EXAMPLES / "current_batch.csv",
        column_mapping=COLUMN_MAPPING,
        units=UNITS,
        metadata={
            "batch_id": "SYNTHETIC-CURRENT",
        },
    )

    comparison = compare_batches(
        reference,
        current,
    )

    # Illustrative thresholds for the synthetic demonstration only.
    rules = {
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
    }

    detection = detect_deviations(
        comparison,
        rules,
    )

    pattern = DiagnosticPattern(
        pattern_id="lower_biomass_higher_substrate",
        title="Lower biomass with higher residual substrate",
        description=(
            "Biomass is below its reference trajectory while "
            "substrate is above its reference trajectory."
        ),
        expected_directions={
            "biomass_g_L": "negative",
            "substrate_g_L": "positive",
        },
        minimum_supporting_variables=2,
    )

    assessment = assess_diagnostic_patterns(
        comparison,
        detection,
        [pattern],
    )

    print("\nTELESTO — Diagnostic Reasoning")
    print("=" * 78)

    print(f"Reference: {assessment.reference_batch_id}")
    print(f"Current:   {assessment.current_batch_id}")

    print("\nDETECTED DEVIATION EVENTS")
    print("-" * 78)

    if not detection.events:
        print("No threshold-exceedance events were detected.")

    for event in detection.events:
        print(
            f"\n{event.variable} | {event.direction}"
        )
        print(
            f"  Interval: {event.start_time_h:.3f}–"
            f"{event.end_time_h:.3f} h"
        )
        print(
            f"  Duration:  {event.duration_h:.3f} h"
        )
        print(
            f"  Peak:      {event.peak_deviation:.4f} "
            f"{event.unit}"
        )
        print(
            f"  Threshold: {event.threshold:.4f} "
            f"{event.unit}"
        )

    print("\nDIAGNOSTIC PATTERN ASSESSMENT")
    print("-" * 78)

    if not assessment.hypotheses:
        print("No configured diagnostic patterns matched.")

    for hypothesis in assessment.hypotheses:

        print(f"\n{hypothesis.title}")
        print(f"  Pattern ID: {hypothesis.pattern_id}")

        print(
            f"  Time window: {hypothesis.start_time_h:.3f}–"
            f"{hypothesis.end_time_h:.3f} h"
        )

        print(
            f"  Duration: {hypothesis.duration_h:.3f} h"
        )

        print(
            f"  Supporting variables: "
            f"{', '.join(hypothesis.supporting_variables) or 'None'}"
        )

        print(
            f"  Contradicting variables: "
            f"{', '.join(hypothesis.contradicting_variables) or 'None'}"
        )

        print(
            f"  No qualifying deviation: "
            f"{', '.join(hypothesis.no_qualifying_deviation_variables) or 'None'}"
        )

        print(
            f"  Unobserved variables: "
            f"{', '.join(hypothesis.unobserved_variables) or 'None'}"
        )

        print(
            f"  Data coverage: "
            f"{hypothesis.data_coverage_fraction:.1%}"
        )

        print("  Evidence:")

        for evidence in hypothesis.evidence:
            print(
                f"    {evidence.variable}: "
                f"{evidence.status}; "
                f"expected={evidence.expected_direction}; "
                f"observed={evidence.observed_direction}"
            )

        print(
            f"  Interpretation: {hypothesis.interpretation_note}"
        )

    if assessment.warnings:
        print("\nWARNINGS")
        for warning in assessment.warnings:
            print(
                f"  [{warning.code}] {warning.message}"
            )

    print("\n" + "=" * 78)
    print("PASS: Diagnostic assessment completed.")
    print(
        "NOTE: This demonstration uses synthetic data and "
        "illustrative thresholds, not real process evidence."
    )


if __name__ == "__main__":
    main()