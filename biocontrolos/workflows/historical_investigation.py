"""End-to-end historical fermentation batch investigation workflow.

This module composes TELESTO's existing ingestion, comparison, deviation,
diagnostic-pattern, and measurement-planning modules. It performs analysis
of completed batches only. It does not control a live process, establish
causality, or authorize measurements or interventions.
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping, Sequence

from biocontrolos.analysis import (
    BatchComparison,
    DeviationDetectionResult,
    DeviationRule,
    DiagnosticAssessment,
    DiagnosticPattern,
    MeasurementConstraints,
    MeasurementOption,
    MeasurementRecommendationResult,
    assess_diagnostic_patterns,
    compare_batches,
    detect_deviations,
    recommend_measurements,
)
from biocontrolos.data.ingestion import (
    FermentationDataset,
    load_fermentation_csv,
)


class HistoricalInvestigationError(TypeError):
    """Raised when the workflow configuration has an invalid structure."""


@dataclass(frozen=True)
class HistoricalInvestigationConfig:
    """Complete, explicit configuration for one historical batch comparison.

    Column mappings and units are specified independently for each file so
    that source CSV schemas do not have to be identical. Thresholds,
    diagnostic signatures, measurement options, and planning constraints are
    supplied by the caller; this workflow invents no process limits.
    """

    reference_csv: str | Path
    current_csv: str | Path
    reference_column_mapping: Mapping[str, str]
    current_column_mapping: Mapping[str, str]
    reference_units: Mapping[str, str]
    current_units: Mapping[str, str]
    deviation_rules: Mapping[str, DeviationRule]
    diagnostic_patterns: Sequence[DiagnosticPattern]
    measurement_options: Sequence[MeasurementOption]
    measurement_constraints: MeasurementConstraints = field(
        default_factory=MeasurementConstraints
    )
    reference_metadata: Mapping[str, str] = field(default_factory=dict)
    current_metadata: Mapping[str, str] = field(default_factory=dict)
    comparison_variables: Sequence[str] | None = None
    escalation_required: bool = False
    escalation_reason: str | None = None


@dataclass(frozen=True)
class InvestigationWarning:
    """Warning normalized across the stages of a historical investigation."""

    stage: str
    code: str
    message: str
    variable: str | None = None
    source_column: str | None = None
    row_number: int | None = None
    measurement_id: str | None = None
    hypothesis_id: str | None = None
    pattern_id: str | None = None


@dataclass(frozen=True)
class HistoricalInvestigationResult:
    """All intermediate and final outputs from one investigation."""

    reference_dataset: FermentationDataset
    current_dataset: FermentationDataset
    comparison: BatchComparison
    deviation_detection: DeviationDetectionResult
    diagnostic_assessment: DiagnosticAssessment
    measurement_plan: MeasurementRecommendationResult
    warnings: tuple[InvestigationWarning, ...]

    @property
    def has_warnings(self) -> bool:
        """Whether any workflow stage emitted a warning."""

        return bool(self.warnings)


def _validate_config(config: HistoricalInvestigationConfig) -> None:
    if not isinstance(config, HistoricalInvestigationConfig):
        raise HistoricalInvestigationError(
            "config must be a HistoricalInvestigationConfig instance."
        )

    mapping_fields = (
        "reference_column_mapping",
        "current_column_mapping",
        "reference_units",
        "current_units",
        "deviation_rules",
        "reference_metadata",
        "current_metadata",
    )
    for field_name in mapping_fields:
        if not isinstance(getattr(config, field_name), Mapping):
            raise HistoricalInvestigationError(
                f"{field_name} must be a mapping."
            )

    sequence_fields = ("diagnostic_patterns", "measurement_options")
    for field_name in sequence_fields:
        value = getattr(config, field_name)
        if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
            raise HistoricalInvestigationError(
                f"{field_name} must be a sequence, not a string."
            )

    if config.comparison_variables is not None:
        if isinstance(config.comparison_variables, (str, bytes)) or not isinstance(
            config.comparison_variables, Sequence
        ):
            raise HistoricalInvestigationError(
                "comparison_variables must be a sequence or None."
            )

    if not isinstance(config.measurement_constraints, MeasurementConstraints):
        raise HistoricalInvestigationError(
            "measurement_constraints must be a MeasurementConstraints instance."
        )

    if not isinstance(config.escalation_required, bool):
        raise HistoricalInvestigationError("escalation_required must be boolean.")

    if config.escalation_required and (
        not isinstance(config.escalation_reason, str)
        or not config.escalation_reason.strip()
    ):
        raise HistoricalInvestigationError(
            "Provide escalation_reason when escalation_required is true."
        )


def _collect_warnings(
    reference: FermentationDataset,
    current: FermentationDataset,
    comparison: BatchComparison,
    detection: DeviationDetectionResult,
    assessment: DiagnosticAssessment,
    measurement_plan: MeasurementRecommendationResult,
) -> tuple[InvestigationWarning, ...]:
    warnings: list[InvestigationWarning] = []

    for issue in reference.warnings:
        warnings.append(InvestigationWarning(
            stage="reference_ingestion",
            code=issue.code,
            message=issue.message,
            source_column=issue.column,
            row_number=issue.row_number,
        ))

    for issue in current.warnings:
        warnings.append(InvestigationWarning(
            stage="current_ingestion",
            code=issue.code,
            message=issue.message,
            source_column=issue.column,
            row_number=issue.row_number,
        ))

    for item in comparison.warnings:
        warnings.append(InvestigationWarning(
            stage="batch_comparison",
            code=item.code,
            message=item.message,
            variable=item.variable,
        ))

    for item in detection.warnings:
        warnings.append(InvestigationWarning(
            stage="deviation_detection",
            code=item.code,
            message=item.message,
            variable=item.variable,
        ))

    for item in assessment.warnings:
        warnings.append(InvestigationWarning(
            stage="diagnostic_assessment",
            code=item.code,
            message=item.message,
            variable=item.variable,
            pattern_id=item.pattern_id,
        ))

    for item in measurement_plan.warnings:
        warnings.append(InvestigationWarning(
            stage="measurement_planning",
            code=item.code,
            message=item.message,
            measurement_id=item.measurement_id,
            hypothesis_id=item.hypothesis_id,
        ))

    return tuple(warnings)


def run_historical_investigation(
    config: HistoricalInvestigationConfig,
) -> HistoricalInvestigationResult:
    """Run ingestion through measurement planning for two completed batches.

    The function deliberately exposes each intermediate result instead of
    collapsing the pipeline into one score. Errors from the existing stage
    APIs (CSVValidationError, BatchComparisonError, and so on) propagate to
    the caller with their original details.
    """

    _validate_config(config)

    reference = load_fermentation_csv(
        config.reference_csv,
        column_mapping=config.reference_column_mapping,
        units=config.reference_units,
        metadata=config.reference_metadata,
    )
    current = load_fermentation_csv(
        config.current_csv,
        column_mapping=config.current_column_mapping,
        units=config.current_units,
        metadata=config.current_metadata,
    )

    comparison = compare_batches(
        reference,
        current,
        variables=config.comparison_variables,
    )
    detection = detect_deviations(
        comparison,
        config.deviation_rules,
    )
    assessment = assess_diagnostic_patterns(
        comparison,
        detection,
        config.diagnostic_patterns,
    )
    measurement_plan = recommend_measurements(
        assessment,
        config.measurement_options,
        config.measurement_constraints,
        escalation_required=config.escalation_required,
        escalation_reason=config.escalation_reason,
    )

    warnings = _collect_warnings(
        reference,
        current,
        comparison,
        detection,
        assessment,
        measurement_plan,
    )

    return HistoricalInvestigationResult(
        reference_dataset=reference,
        current_dataset=current,
        comparison=comparison,
        deviation_detection=detection,
        diagnostic_assessment=assessment,
        measurement_plan=measurement_plan,
        warnings=warnings,
    )
