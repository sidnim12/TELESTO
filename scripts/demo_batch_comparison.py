
"""Run a reproducible end-to-end fermentation batch comparison."""

from pathlib import Path
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
from biocontrolos.analysis import compare_batches
from biocontrolos.data.ingestion import load_fermentation_csv


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples" / "fermentation"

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

    result = compare_batches(reference, current)

    print("\nTELESTO — Batch Comparison")
    print("=" * 75)
    print(f"Reference batch: {result.reference_batch_id}")
    print(f"Current batch:   {result.current_batch_id}")
    print(
        f"Shared duration: {result.overlap_start_h:.2f}–"
        f"{result.overlap_end_h:.2f} h"
    )

    print("\nVARIABLE COMPARISON")
    print("-" * 75)

    for name, metrics in result.variables.items():
        print(f"\n{name} ({metrics.unit})")
        print(f"  Compared points: {metrics.compared_points}")
        print(f"  MAE:             {metrics.mae:.4f}")
        print(f"  RMSE:            {metrics.rmse:.4f}")
        print(f"  Maximum error:   {metrics.max_absolute_deviation:.4f}")
        print(f"  Signed bias:     {metrics.signed_bias:.4f}")

    if result.warnings:
        print("\nWARNINGS")
        for warning in result.warnings:
            print(f"  [{warning.code}] {warning.message}")

    print("\n" + "=" * 75)
    print("PASS: Batch comparison completed.")
    print("NOTE: Demonstration uses synthetic data, not real process evidence.")


if __name__ == "__main__":
    main()
