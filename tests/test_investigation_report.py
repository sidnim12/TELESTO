import json
from pathlib import Path

from biocontrolos.reporting.investigation_report import (
    _sha256_file,
    _to_json_compatible,
)


def test_sha256_is_deterministic(tmp_path: Path):
    source = tmp_path / "sample.csv"
    source.write_text("time,value\n0,1\n1,2\n", encoding="utf-8")

    first = _sha256_file(source)
    second = _sha256_file(source)

    assert first == second
    assert len(first) == 64


def test_json_conversion_handles_paths_and_tuples():
    value = {
        "source": Path("batch.csv"),
        "variables": ("pH", "biomass"),
        "valid": True,
    }

    converted = _to_json_compatible(value)

    assert converted == {
        "source": "batch.csv",
        "variables": ["pH", "biomass"],
        "valid": True,
    }

    # Also ensure the converted object is serializable.
    json.dumps(converted)


def test_non_finite_float_becomes_null():
    converted = _to_json_compatible({
        "value": float("nan"),
    })

    assert converted["value"] is None