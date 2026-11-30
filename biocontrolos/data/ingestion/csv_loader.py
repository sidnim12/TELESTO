
"""CSV ingestion for historical fermentation batch data.

The loader preserves row order and missing measurements, applies only
explicitly supported unit conversions, and reports validation issues.
"""

import csv
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping


SUPPORTED_VARIABLES = {
    "biomass_g_L",
    "substrate_g_L",
    "product_g_L",
    "pH",
    "temperature_C",
    "dissolved_oxygen",
    "volume_L",
    "agitation_rpm",
    "feed_rate_L_h",
    "aeration_rate",
}

ALIASES = {
    "time_h": {"time", "elapsed time", "time hours", "time h"},
    "biomass_g_L": {"biomass", "cell density", "biomass g l"},
    "substrate_g_L": {"substrate", "glucose", "substrate g l"},
    "product_g_L": {"product", "penicillin", "product g l"},
    "pH": {"ph"},
    "temperature_C": {"temperature", "temp", "temperature c"},
    "dissolved_oxygen": {"do", "dissolved oxygen"},
    "volume_L": {"volume", "reactor volume", "volume l"},
    "agitation_rpm": {"agitation", "agitation rpm", "rpm"},
    "feed_rate_L_h": {"feed rate", "feed rate l h"},
    "aeration_rate": {"aeration", "aeration rate"},
}

MISSING_TOKENS = {"", "na", "n/a", "null", "none"}


@dataclass(frozen=True)
class ValidationIssue:
    """One data validation warning or error."""

    severity: str
    code: str
    message: str
    row_number: int | None = None
    column: str | None = None


class CSVValidationError(ValueError):
    """Raised when a CSV cannot be safely converted into a batch."""

    def __init__(self, issues: list[ValidationIssue]) -> None:
        self.issues = tuple(issues)
        details = "\n".join(
            f"[{issue.code}] {issue.message}" for issue in issues
        )
        super().__init__(f"CSV validation failed:\n{details}")


@dataclass(frozen=True)
class FermentationDataset:
    """Standardized time-series data from one fermentation batch."""

    time_h: tuple[float, ...]
    measurements: Mapping[str, tuple[float | None, ...]]
    units: Mapping[str, str]
    source_units: Mapping[str, str]
    source_columns: Mapping[str, str]
    metadata: Mapping[str, str]
    source_path: str
    warnings: tuple[ValidationIssue, ...]

    @property
    def row_count(self) -> int:
        return len(self.time_h)

    @property
    def variable_names(self) -> tuple[str, ...]:
        return tuple(self.measurements.keys())


def _normalise_header(value: str) -> str:
    """Normalize a column header for alias suggestions."""
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()


def suggest_column_mapping(headers: list[str]) -> dict[str, str]:
    """Suggest mappings; callers must let users review and confirm them."""
    normalized_headers = {
        _normalise_header(header): header for header in headers
    }

    suggestions: dict[str, str] = {}

    for canonical, aliases in ALIASES.items():
        candidates = {_normalise_header(alias) for alias in aliases}
        candidates.add(_normalise_header(canonical))

        for candidate in candidates:
            if candidate in normalized_headers:
                suggestions[canonical] = normalized_headers[candidate]
                break

    return suggestions


def _normalise_unit(unit: str) -> str:
    """Normalize spelling without guessing a unit."""
    return (
        unit.strip()
        .lower()
        .replace("°", "deg")
        .replace(" ", "")
    )


def _unit_conversion(
    variable: str,
    source_unit: str,
) -> tuple[str, float, float]:
    """Return (output unit, multiplier, offset) for supported conversions."""
    unit = _normalise_unit(source_unit)

    rules: dict[str, dict[str, tuple[str, float, float]]] = {
        "time_h": {
            "h": ("h", 1.0, 0.0),
            "hr": ("h", 1.0, 0.0),
            "hour": ("h", 1.0, 0.0),
            "hours": ("h", 1.0, 0.0),
            "min": ("h", 1 / 60, 0.0),
            "minute": ("h", 1 / 60, 0.0),
            "minutes": ("h", 1 / 60, 0.0),
            "s": ("h", 1 / 3600, 0.0),
            "sec": ("h", 1 / 3600, 0.0),
            "seconds": ("h", 1 / 3600, 0.0),
        },
        "biomass_g_L": {
            "g/l": ("g/L", 1.0, 0.0),
            "mg/l": ("g/L", 0.001, 0.0),
            "kg/m3": ("g/L", 1.0, 0.0),
        },
        "substrate_g_L": {
            "g/l": ("g/L", 1.0, 0.0),
            "mg/l": ("g/L", 0.001, 0.0),
            "kg/m3": ("g/L", 1.0, 0.0),
        },
        "product_g_L": {
            "g/l": ("g/L", 1.0, 0.0),
            "mg/l": ("g/L", 0.001, 0.0),
            "kg/m3": ("g/L", 1.0, 0.0),
        },
        "pH": {
            "1": ("1", 1.0, 0.0),
            "dimensionless": ("1", 1.0, 0.0),
        },
        "temperature_C": {
            "c": ("degC", 1.0, 0.0),
            "degc": ("degC", 1.0, 0.0),
            "celsius": ("degC", 1.0, 0.0),
            "k": ("degC", 1.0, -273.15),
            "kelvin": ("degC", 1.0, -273.15),
            "f": ("degC", 5 / 9, -160 / 9),
            "degf": ("degC", 5 / 9, -160 / 9),
            "fahrenheit": ("degC", 5 / 9, -160 / 9),
        },
        "volume_L": {
            "l": ("L", 1.0, 0.0),
            "liter": ("L", 1.0, 0.0),
            "litre": ("L", 1.0, 0.0),
            "ml": ("L", 0.001, 0.0),
            "m3": ("L", 1000.0, 0.0),
        },
        "dissolved_oxygen": {
            "%": ("% saturation", 1.0, 0.0),
            "percent": ("% saturation", 1.0, 0.0),
            "%saturation": ("% saturation", 1.0, 0.0),
            "percent saturation": ("% saturation", 1.0, 0.0),
            "mg/l": ("mg/L", 1.0, 0.0),
        },
        "agitation_rpm": {
            "rpm": ("rpm", 1.0, 0.0),
            "rev/min": ("rpm", 1.0, 0.0),
        },
        "feed_rate_L_h": {
            "l/h": ("L/h", 1.0, 0.0),
            "l/hr": ("L/h", 1.0, 0.0),
            "ml/min": ("L/h", 0.06, 0.0),
            "l/min": ("L/h", 60.0, 0.0),
        },
    }

    if variable == "aeration_rate":
        if not source_unit.strip():
            raise ValueError("Aeration rate requires an explicit unit.")
        # Preserve the supplied unit. No aeration conversion is assumed yet.
        return source_unit.strip(), 1.0, 0.0

    if variable not in rules or unit not in rules[variable]:
        supported = ", ".join(rules.get(variable, {}).keys())
        raise ValueError(
            f"Unsupported unit {source_unit!r} for {variable}. "
            f"Supported units: {supported or 'none'}."
        )

    return rules[variable][unit]


def load_fermentation_csv(
    path: str | Path,
    column_mapping: Mapping[str, str],
    units: Mapping[str, str],
    metadata: Mapping[str, str] | None = None,
) -> FermentationDataset:
    """Load one CSV using an explicit canonical-to-source column mapping.

    `column_mapping` maps canonical variable names to exact CSV headers.
    `units` maps canonical variable names to the units in the source CSV.
    Missing measurement cells are preserved as None and reported as warnings.
    Invalid numeric values and invalid time ordering raise CSVValidationError.
    """
    source_path = Path(path)
    errors: list[ValidationIssue] = []
    warnings: list[ValidationIssue] = []

    def add_error(
        code: str,
        message: str,
        row_number: int | None = None,
        column: str | None = None,
    ) -> None:
        errors.append(
            ValidationIssue("error", code, message, row_number, column)
        )

    if not source_path.is_file():
        raise FileNotFoundError(f"CSV file not found: {source_path}")

    if "time_h" not in column_mapping:
        add_error(
            "missing_time_mapping",
            "column_mapping must include 'time_h'.",
        )

    mapped_variables = [key for key in column_mapping if key != "time_h"]

    if not mapped_variables:
        add_error(
            "missing_measurements",
            "Map at least one process measurement besides time_h.",
        )

    for variable in column_mapping:
        if variable != "time_h" and variable not in SUPPORTED_VARIABLES:
            add_error(
                "unsupported_variable",
                f"Unsupported canonical variable: {variable!r}.",
            )

    source_columns = list(column_mapping.values())
    if len(source_columns) != len(set(source_columns)):
        add_error(
            "duplicate_source_mapping",
            "A CSV column cannot map to more than one canonical variable.",
        )

    conversions: dict[str, tuple[str, float, float]] = {}
    source_units: dict[str, str] = {}
    output_units: dict[str, str] = {}

    for variable in column_mapping:
        source_unit = units.get(variable, "")

        if not source_unit.strip():
            add_error(
                "missing_unit",
                f"An explicit unit is required for {variable}.",
                column=column_mapping[variable],
            )
            continue

        try:
            conversion = _unit_conversion(variable, source_unit)
        except ValueError as exc:
            add_error(
                "unsupported_unit",
                str(exc),
                column=column_mapping[variable],
            )
            continue

        conversions[variable] = conversion
        output_units[variable] = conversion[0]
        source_units[variable] = source_unit.strip()

    if errors:
        raise CSVValidationError(errors)

    time_values: list[float] = []
    measurement_values: dict[str, list[float | None]] = {
        variable: [] for variable in mapped_variables
    }
    missing_counts = {variable: 0 for variable in mapped_variables}

    try:
        with source_path.open(
            "r", encoding="utf-8-sig", newline=""
        ) as csv_file:
            reader = csv.DictReader(csv_file)

            if not reader.fieldnames:
                add_error("empty_csv", "CSV has no header row.")
                raise CSVValidationError(errors)

            headers = [header.strip() for header in reader.fieldnames]

            if any(not header for header in headers):
                add_error("empty_header", "CSV contains an empty column header.")

            if len(headers) != len(set(headers)):
                add_error(
                    "duplicate_headers",
                    "CSV contains duplicate column headers.",
                )

            reader.fieldnames = headers

            for variable, source_column in column_mapping.items():
                if source_column not in headers:
                    add_error(
                        "missing_source_column",
                        f"Mapped column {source_column!r} for "
                        f"{variable!r} was not found.",
                        column=source_column,
                    )

            if errors:
                raise CSVValidationError(errors)

            used_columns = set(source_columns)
            for header in headers:
                if header not in used_columns:
                    warnings.append(
                        ValidationIssue(
                            "warning",
                            "unmapped_column",
                            f"Column {header!r} is not mapped and will be ignored.",
                            column=header,
                        )
                    )

            for row_number, row in enumerate(reader, start=2):
                if not row or all(
                    value is None or not value.strip()
                    for key, value in row.items()
                    if key is not None
                ):
                    continue

                if row.get(None):
                    add_error(
                        "extra_values",
                        "Row contains more values than the header.",
                        row_number,
                    )
                    continue

                parsed_row: dict[str, float | None] = {}

                for variable, source_column in column_mapping.items():
                    raw_value = row.get(source_column)
                    text_value = raw_value.strip() if raw_value else ""

                    if text_value.lower() in MISSING_TOKENS:
                        parsed_row[variable] = None
                        if variable == "time_h":
                            add_error(
                                "missing_time",
                                "Time value cannot be missing.",
                                row_number,
                                source_column,
                            )
                        else:
                            missing_counts[variable] += 1
                        continue

                    try:
                        numeric_value = float(text_value)
                    except ValueError:
                        add_error(
                            "invalid_number",
                            f"Value {text_value!r} is not numeric.",
                            row_number,
                            source_column,
                        )
                        parsed_row[variable] = None
                        continue

                    if not math.isfinite(numeric_value):
                        add_error(
                            "non_finite_value",
                            f"Value {text_value!r} is not finite.",
                            row_number,
                            source_column,
                        )
                        parsed_row[variable] = None
                        continue

                    _, multiplier, offset = conversions[variable]
                    parsed_row[variable] = (
                        numeric_value * multiplier + offset
                    )

                current_time = parsed_row.get("time_h")

                if current_time is not None:
                    if time_values and current_time <= time_values[-1]:
                        add_error(
                            "invalid_time_order",
                            "Time values must be strictly increasing; "
                            "duplicates are not allowed.",
                            row_number,
                            column_mapping["time_h"],
                        )
                    time_values.append(current_time)

                for variable in mapped_variables:
                    measurement_values[variable].append(
                        parsed_row.get(variable)
                    )

    except csv.Error as exc:
        add_error("csv_parse_error", f"Could not parse CSV: {exc}")

    if not time_values:
        add_error("no_data_rows", "CSV contains no usable data rows.")

    for variable, count in missing_counts.items():
        if count:
            warnings.append(
                ValidationIssue(
                    "warning",
                    "missing_measurements",
                    f"{count} missing value(s) found in {variable}; "
                    "they were preserved as None.",
                    column=column_mapping[variable],
                )
            )

    if errors:
        raise CSVValidationError(errors)

    return FermentationDataset(
        time_h=tuple(time_values),
        measurements={
            variable: tuple(values)
            for variable, values in measurement_values.items()
        },
        units=output_units,
        source_units=source_units,
        source_columns=dict(column_mapping),
        metadata=dict(metadata or {}),
        source_path=str(source_path.resolve()),
        warnings=tuple(warnings),
    )
