import pytest

from biocontrolos.data.ingestion import (
    CSVValidationError,
    load_fermentation_csv,
    suggest_column_mapping,
)


def test_loads_csv_and_preserves_missing_values(tmp_path):
    path = tmp_path / "batch.csv"
    path.write_text(
        "Elapsed Time (min),Biomass,Glucose,DO\n"
        "0,1.0,10.0,80\n"
        "60,1.5,,75\n"
        "120,2.0,7.0,70\n",
        encoding="utf-8",
    )

    dataset = load_fermentation_csv(
        path,
        column_mapping={
            "time_h": "Elapsed Time (min)",
            "biomass_g_L": "Biomass",
            "substrate_g_L": "Glucose",
            "dissolved_oxygen": "DO",
        },
        units={
            "time_h": "min",
            "biomass_g_L": "g/L",
            "substrate_g_L": "g/L",
            "dissolved_oxygen": "% saturation",
        },
        metadata={"batch_id": "TEST-001"},
    )

    assert dataset.row_count == 3
    assert dataset.time_h == (0.0, 1.0, 2.0)
    assert dataset.measurements["biomass_g_L"] == (1.0, 1.5, 2.0)
    assert dataset.measurements["substrate_g_L"] == (10.0, None, 7.0)
    assert dataset.metadata["batch_id"] == "TEST-001"
    assert any(
        issue.code == "missing_measurements"
        for issue in dataset.warnings
    )


def test_converts_temperature_from_kelvin(tmp_path):
    path = tmp_path / "temperature.csv"
    path.write_text(
        "Time,Temperature\n0,298.15\n1,303.15\n",
        encoding="utf-8",
    )

    dataset = load_fermentation_csv(
        path,
        column_mapping={
            "time_h": "Time",
            "temperature_C": "Temperature",
        },
        units={
            "time_h": "h",
            "temperature_C": "K",
        },
    )

    assert dataset.measurements["temperature_C"] == pytest.approx(
        (25.0, 30.0)
    )


def test_rejects_non_numeric_measurement(tmp_path):
    path = tmp_path / "invalid.csv"
    path.write_text(
        "Time,Biomass\n0,1.0\n1,unknown\n",
        encoding="utf-8",
    )

    with pytest.raises(CSVValidationError) as exc:
        load_fermentation_csv(
            path,
            {"time_h": "Time", "biomass_g_L": "Biomass"},
            {"time_h": "h", "biomass_g_L": "g/L"},
        )

    assert any(
        issue.code == "invalid_number"
        for issue in exc.value.issues
    )


def test_rejects_duplicate_timestamps(tmp_path):
    path = tmp_path / "bad_time.csv"
    path.write_text(
        "Time,Biomass\n0,1.0\n1,1.2\n1,1.4\n",
        encoding="utf-8",
    )

    with pytest.raises(CSVValidationError) as exc:
        load_fermentation_csv(
            path,
            {"time_h": "Time", "biomass_g_L": "Biomass"},
            {"time_h": "h", "biomass_g_L": "g/L"},
        )

    assert any(
        issue.code == "invalid_time_order"
        for issue in exc.value.issues
    )


def test_suggests_column_mappings():
    suggestions = suggest_column_mapping(
        ["Time (h)", "Biomass (g/L)", "Glucose", "DO"]
    )

    assert suggestions["time_h"] == "Time (h)"
    assert suggestions["biomass_g_L"] == "Biomass (g/L)"
    assert suggestions["substrate_g_L"] == "Glucose"
    assert suggestions["dissolved_oxygen"] == "DO"
