
"""Reproducible Markdown and JSON reports for TELESTO investigations.

Reports preserve the outputs of the analysis pipeline and record source
file hashes. They do not establish causality or validate process limits.
"""

from __future__ import annotations

from dataclasses import fields, is_dataclass
from datetime import datetime, timezone
from enum import Enum
import hashlib
import json
import math
from pathlib import Path
from typing import Any

from biocontrolos.workflows import (
    HistoricalInvestigationConfig,
    HistoricalInvestigationResult,
)


class InvestigationReportError(ValueError):
    """Raised when report generation inputs are invalid."""


def _sha256_file(path: Path) -> str:
    """Calculate a file's SHA-256 digest without loading it all into memory."""

    digest = hashlib.sha256()

    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)

    return digest.hexdigest()


def _to_json_compatible(value: Any) -> Any:
    """Convert nested dataclasses and common Python values to JSON values."""

    if is_dataclass(value) and not isinstance(value, type):
        return {
            item.name: _to_json_compatible(getattr(value, item.name))
            for item in fields(value)
        }

    if isinstance(value, dict):
        return {
            str(key): _to_json_compatible(item)
            for key, item in value.items()
        }

    if isinstance(value, (tuple, list)):
        return [_to_json_compatible(item) for item in value]

    if isinstance(value, Path):
        return str(value)

    if isinstance(value, Enum):
        return value.value

    if isinstance(value, float) and not math.isfinite(value):
        return None

    if value is None or isinstance(value, (str, int, float, bool)):
        return value

    raise InvestigationReportError(
        f"Unsupported value for JSON serialization: {type(value).__name__}"
    )


def _markdown_cell(value: Any) -> str:
    """Escape values for safe Markdown table cells."""

    text = str(value)
    return text.replace("|", "\\|").replace("\n", " ").replace("\r", " ")


def _source_metadata(path_value: str | Path) -> dict[str, Any]:
    """Return reproducibility metadata for one source CSV."""

    path = Path(path_value).expanduser()

    if not path.is_file():
        raise InvestigationReportError(
            f"Source CSV does not exist or is not a file: {path}"
        )

    return {
        "file_name": path.name,
        "file_size_bytes": path.stat().st_size,
        "sha256": _sha256_file(path),
    }


def _comparison_section(result: HistoricalInvestigationResult) -> list[str]:
    lines = [
        "## 1. Batch comparison",
        "",
        "| Variable | Unit | MAE | RMSE | Maximum deviation | Coverage |",
        "|---|---|---:|---:|---:|---:|",
    ]

    for name, item in sorted(result.comparison.variables.items()):
        lines.append(
            "| "
            + " | ".join(
                _markdown_cell(value)
                for value in (
                    name,
                    item.unit,
                    f"{item.mae:.5f}",
                    f"{item.rmse:.5f}",
                    f"{item.max_absolute_deviation:.5f}",
                    f"{item.coverage_fraction:.1%}",
                )
            )
            + " |"
        )

    lines.append("")
    lines.append(
        f"Shared time interval: "
        f"{result.comparison.overlap_start_h:.3f}–"
        f"{result.comparison.overlap_end_h:.3f} h"
    )
    lines.append("")

    return lines


def _deviation_section(result: HistoricalInvestigationResult) -> list[str]:
    lines = [
        "## 2. Detected deviations",
        "",
    ]

    events = result.deviation_detection.events

    if not events:
        lines.append("No configured threshold-exceedance events were detected.")
        lines.append("")
        return lines

    lines.extend([
        "| Variable | Direction | Start (h) | End (h) | Duration (h) | Peak deviation | Threshold |",
        "|---|---|---:|---:|---:|---:|---:|",
    ])

    for event in events:
        lines.append(
            "| "
            + " | ".join(
                _markdown_cell(value)
                for value in (
                    event.variable,
                    event.direction,
                    f"{event.start_time_h:.3f}",
                    f"{event.end_time_h:.3f}",
                    f"{event.duration_h:.3f}",
                    f"{event.peak_deviation:.5f} {event.unit}",
                    f"{event.threshold:.5f} {event.unit}",
                )
            )
            + " |"
        )

    lines.append("")
    return lines


def _diagnostic_section(result: HistoricalInvestigationResult) -> list[str]:
    lines = [
        "## 3. Diagnostic pattern assessment",
        "",
    ]

    hypotheses = result.diagnostic_assessment.hypotheses

    if not hypotheses:
        lines.append("No configured diagnostic patterns matched.")
        lines.append("")
    else:
        for hypothesis in hypotheses:
            lines.extend([
                f"### {hypothesis.title}",
                "",
                f"- Pattern ID: `{hypothesis.pattern_id}`",
                f"- Hypothesis ID: `{hypothesis.hypothesis_id}`",
                (
                    f"- Time window: {hypothesis.start_time_h:.3f}–"
                    f"{hypothesis.end_time_h:.3f} h"
                ),
                f"- Duration: {hypothesis.duration_h:.3f} h",
                (
                    f"- Supporting variables: "
                    f"{', '.join(hypothesis.supporting_variables) or 'None'}"
                ),
                (
                    f"- Contradicting variables: "
                    f"{', '.join(hypothesis.contradicting_variables) or 'None'}"
                ),
                (
                    f"- Ambiguous variables: "
                    f"{', '.join(hypothesis.ambiguous_variables) or 'None'}"
                ),
                (
                    f"- Unobserved variables: "
                    f"{', '.join(hypothesis.unobserved_variables) or 'None'}"
                ),
                (
                    f"- Data coverage: "
                    f"{hypothesis.data_coverage_fraction:.1%}"
                ),
                "",
                f"> {hypothesis.interpretation_note}",
                "",
                "**Evidence by variable**",
                "",
                "| Variable | Status | Expected direction | Observed direction |",
                "|---|---|---|---|",
            ])

            for evidence in hypothesis.evidence:
                lines.append(
                    "| "
                    + " | ".join(
                        _markdown_cell(value)
                        for value in (
                            evidence.variable,
                            evidence.status,
                            evidence.expected_direction,
                            evidence.observed_direction or "Unknown",
                        )
                    )
                    + " |"
                )

            lines.append("")

    return lines


def _measurement_section(result: HistoricalInvestigationResult) -> list[str]:
    plan = result.measurement_plan

    lines = [
        "## 4. Measurement plan",
        "",
        f"- Decision: **{plan.action}**",
        f"- Context: `{plan.context}`",
        f"- Reason: {plan.reason}",
        f"- Evidence-gap coverage: {plan.gap_coverage_fraction:.1%}",
        (
            f"- Estimated total cost: "
            f"{plan.estimated_total_cost:.2f} {plan.cost_unit}"
        ),
        "",
    ]

    if not plan.recommendations:
        lines.extend([
            "No measurement options were selected.",
            "",
        ])
    else:
        lines.extend([
            "| Measurement | Variables | Instances | Estimated cost | Turnaround (h) |",
            "|---|---|---:|---:|---:|",
        ])

        for item in plan.recommendations:
            lines.append(
                "| "
                + " | ".join(
                    _markdown_cell(value)
                    for value in (
                        item.label,
                        ", ".join(item.target_variables),
                        item.measurement_instances,
                        f"{item.estimated_total_cost:.2f} {item.cost_unit}",
                        f"{item.turnaround_h:.2f}",
                    )
                )
                + " |"
            )

        lines.append("")

    if plan.uncovered_targets:
        lines.extend([
            "**Uncovered evidence gaps**",
            "",
        ])

        for target in plan.uncovered_targets:
            lines.append(
                f"- `{target.hypothesis_id}`: "
                f"{', '.join(target.unresolved_variables)}"
            )

        lines.append("")

    lines.extend([
        f"> {plan.interpretation_note}",
        "",
    ])

    return lines


def _warning_section(result: HistoricalInvestigationResult) -> list[str]:
    lines = [
        "## 5. Warnings and limitations",
        "",
    ]

    if not result.warnings:
        lines.extend([
            "No warnings were emitted by the configured workflow stages.",
            "",
        ])
        return lines

    for warning in result.warnings:
        location = []

        if warning.variable:
            location.append(f"variable={warning.variable}")

        if warning.source_column:
            location.append(f"column={warning.source_column}")

        if warning.row_number is not None:
            location.append(f"row={warning.row_number}")

        suffix = f" ({', '.join(location)})" if location else ""

        lines.append(
            f"- **{warning.stage} / {warning.code}**{suffix}: "
            f"{warning.message}"
        )

    lines.append("")
    return lines


def _provenance_section(
    config: HistoricalInvestigationConfig,
    generated_at: str,
    source_metadata: dict[str, Any],
) -> list[str]:
    return [
        "## 6. Data provenance",
        "",
        f"- Report generated at: `{generated_at}`",
        f"- Reference source: `{source_metadata['reference']['file_name']}`",
        f"- Reference SHA-256: `{source_metadata['reference']['sha256']}`",
        f"- Current source: `{source_metadata['current']['file_name']}`",
        f"- Current SHA-256: `{source_metadata['current']['sha256']}`",
        "",
        "Input file hashes identify the exact source-file contents used.",
        "",
        "## 7. Scientific and operational limitations",
        "",
        "- This report analyzes completed historical batches only.",
        "- Thresholds and diagnostic patterns are user-configured.",
        "- Pattern matches are observational and do not prove causation.",
        "- Measurement options and costs come from the supplied catalogue.",
        "- Measurement plans require qualified human review.",
        "- This report does not authorize process changes or interventions.",
        "",
    ]


def generate_investigation_report(
    result: HistoricalInvestigationResult,
    config: HistoricalInvestigationConfig,
    output_directory: str | Path,
    *,
    report_name: str = "telesto_investigation",
) -> tuple[Path, Path]:
    """Write a Markdown report and JSON record for an investigation.

    Returns
    -------
    tuple[Path, Path]
        Paths to the generated Markdown and JSON reports.
    """

    if not isinstance(result, HistoricalInvestigationResult):
        raise InvestigationReportError(
            "result must be a HistoricalInvestigationResult."
        )

    if not isinstance(config, HistoricalInvestigationConfig):
        raise InvestigationReportError(
            "config must be a HistoricalInvestigationConfig."
        )

    if (
        not isinstance(report_name, str)
        or not report_name.strip()
        or Path(report_name).name != report_name
        or report_name in {".", ".."}
    ):
        raise InvestigationReportError(
            "report_name must be a non-empty filename stem."
        )

    output_dir = Path(output_directory)
    output_dir.mkdir(parents=True, exist_ok=True)

    generated_at = datetime.now(timezone.utc).isoformat()

    source_metadata = {
        "reference": _source_metadata(config.reference_csv),
        "current": _source_metadata(config.current_csv),
    }

    payload = {
        "schema_version": "1.0",
        "generated_at_utc": generated_at,
        "source_files": source_metadata,
        "configuration": _to_json_compatible(config),
        "investigation": _to_json_compatible(result),
    }

    markdown_lines = [
        "# TELESTO Fermentation Investigation Report",
        "",
        f"Generated: `{generated_at}`",
        "",
        "## Investigation overview",
        "",
        f"- Reference batch: `{result.comparison.reference_batch_id}`",
        f"- Current batch: `{result.comparison.current_batch_id}`",
        f"- Compared variables: {len(result.comparison.variables)}",
        f"- Detected deviation events: {len(result.deviation_detection.events)}",
        f"- Diagnostic hypotheses: {len(result.diagnostic_assessment.hypotheses)}",
        f"- Measurement decision: **{result.measurement_plan.action}**",
        f"- Workflow warnings: {len(result.warnings)}",
        "",
    ]

    markdown_lines.extend(_comparison_section(result))
    markdown_lines.extend(_deviation_section(result))
    markdown_lines.extend(_diagnostic_section(result))
    markdown_lines.extend(_measurement_section(result))
    markdown_lines.extend(_warning_section(result))
    markdown_lines.extend(
        _provenance_section(config, generated_at, source_metadata)
    )

    markdown_path = output_dir / f"{report_name}.md"
    json_path = output_dir / f"{report_name}.json"

    markdown_path.write_text(
        "\n".join(markdown_lines),
        encoding="utf-8",
    )

    json_path.write_text(
        json.dumps(
            payload,
            indent=2,
            ensure_ascii=False,
            allow_nan=False,
        )
        + "\n",
        encoding="utf-8",
    )

    return markdown_path, json_path
