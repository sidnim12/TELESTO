
from pathlib import Path

from biocontrolos.analysis import compare_batches
from biocontrolos.data.ingestion import load_fermentation_csv


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples" / "fermentation"

COLUMNS = {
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


def test_example_csvs_produce_reproducible_comparison():
    reference = load_fermentation_csv(
        EXAMPLES / "reference_batch.csv",
        COLUMNS,
        UNITS,
        metadata={"batch_id": "REFERENCE"},
    )

    current = load_fermentation_csv(
        EXAMPLES / "current_batch.csv",
        COLUMNS,
        UNITS,
        metadata={"batch_id": "CURRENT"},
    )

    result_1 = compare_batches(reference, current)
    result_2 = compare_batches(reference, current)

    assert set(result_1.variables) == set(COLUMNS) - {"time_h"}

    assert result_1.reference_batch_id == "REFERENCE"
    assert result_1.current_batch_id == "CURRENT"

    for variable in result_1.variables:
        first = result_1.variables[variable]
        second = result_2.variables[variable]

        assert first.mae > 0
        assert first.rmse == second.rmse
        assert first.signed_bias == second.signed_bias
        assert first.time_h == second.time_h
