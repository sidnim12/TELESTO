"""Run TELESTO's descriptive data-quality profile on a synthetic batch."""

from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from biocontrolos.analysis import profile_dataset_quality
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
    dataset = load_fermentation_csv(
        path=EXAMPLES / "current_batch.csv",
        column_mapping=COLUMN_MAPPING,
        units=UNITS,
        metadata={"batch_id": "SYNTHETIC-CURRENT"},
    )

    profile = profile_dataset_quality(
        dataset,
        maximum_gap_h=3.0,
    )

    print("\nTELESTO — Data Quality Profile")
    print("=" * 78)
    print(f"Batch:          {profile.batch_id}")
    print(f"Rows:           {profile.row_count}")
    print(f"Variables:      {profile.variable_count}")
    print(f"Duration:       {profile.duration_h:.3f} h")
    print(
        f"Completeness:   "
        f"{profile.measurement_completeness_fraction:.1%}"
    )
    print(
        f"Rows with gaps: {profile.rows_with_missing_measurements} "
        f"({profile.row_missingness_fraction:.1%})"
    )

    print("\nVARIABLE PROFILES")
    print("-" * 78)

    for variable, item in profile.variable_profiles.items():
        print(
            f"{variable}: "
            f"observed={item.observed_count}/{item.row_count}, "
            f"missing={item.missing_count}, "
            f"missingness={item.missing_fraction:.1%}, "
            f"zeros={item.zero_count}"
        )

        print(
            f"  Range: {item.min_value} to {item.max_value} {item.unit}"
        )

        print(
            f"  Mean: {item.mean_value}; "
            f"median: {item.median_value}; "
            f"population std: {item.population_std}"
        )

        for run in item.missing_runs:
            print(
                f"  Missing run: positions {run.start_index}–"
                f"{run.end_index}, time {run.start_time_h:.3f}–"
                f"{run.end_time_h:.3f} h"
            )

    print("\nSAMPLING PROFILE")
    print("-" * 78)
    sampling = profile.sampling
    print(f"Intervals:       {sampling.interval_count}")
    print(f"Minimum:         {sampling.min_interval_h} h")
    print(f"Median:          {sampling.median_interval_h} h")
    print(f"Mean:            {sampling.mean_interval_h} h")
    print(f"Maximum:         {sampling.max_interval_h} h")
    print(f"Configured gap:  {sampling.maximum_gap_threshold_h} h")
    print(
        f"Flagged gaps:    {len(sampling.gaps_exceeding_threshold)}"
    )

    print("\nFINDINGS")
    print("-" * 78)

    if not profile.findings:
        print("No missingness or configured time-gap findings.")
    else:
        for finding in profile.findings:
            print(f"[{finding.code}] {finding.message}")

    print("\nINGESTION WARNINGS")
    print("-" * 78)

    if not profile.ingestion_warnings:
        print("No ingestion warnings.")
    else:
        for warning in profile.ingestion_warnings:
            print(f"[{warning.code}] {warning.message}")

    print("\n" + "=" * 78)
    print("PASS: Data quality profiling completed.")
    print(
        "NOTE: This is descriptive profiling. It does not establish "
        "measurement validity, explain missingness, or certify process data."
    )


if __name__ == "__main__":
    main()