"""Transparent measurement planning for fermentation diagnostics.

This module proposes measurements only for diagnostic signals that are
unobserved or ambiguous in a DiagnosticAssessment. It uses an explicit
measurement catalogue, user-supplied costs, availability, turnaround times,
and operational context.

The planner does not estimate probabilities, entropy, expected information
gain, biological causes, or process safety. Its coverage score counts
configured evidence gaps addressed; it is not an information-gain estimate.
"""

from dataclasses import dataclass
import math
from typing import Literal, Mapping, Sequence

from .diagnostic_reasoning import DiagnosticAssessment


DecisionAction = Literal["MEASURE", "WAIT", "ESCALATE"]
MeasurementContext = Literal["next_batch", "retained_sample"]

SUPPORTED_CONTEXTS = {"next_batch", "retained_sample"}


class MeasurementRecommendationError(ValueError):
    """Raised when measurement-planning inputs are invalid."""


@dataclass(frozen=True)
class MeasurementOption:
    """One measurement method from an engineer-maintained catalogue.

    cost_per_measurement is the estimated cost of one measurement session
    in the cost unit declared by MeasurementConstraints. If an option is a
    multi-analyte panel, one session may cover multiple variables.

    measures_variables lists canonical TELESTO variable names that this
    method can measure. contexts states where the measurement is feasible.
    """

    measurement_id: str
    label: str
    description: str
    measures_variables: tuple[str, ...]
    cost_per_measurement: float
    turnaround_h: float
    available: bool = True
    contexts: tuple[MeasurementContext, ...] = ("next_batch",)


@dataclass(frozen=True)
class MeasurementConstraints:
    """User-specified planning limits; no default process limits are assumed."""

    cost_unit: str = "cost units"
    max_total_cost: float | None = None
    max_turnaround_h: float | None = None
    max_measurement_instances: int = 5
    context: MeasurementContext = "next_batch"


@dataclass(frozen=True)
class MeasurementTarget:
    """One hypothesis window containing signals needing more evidence."""

    hypothesis_id: str
    pattern_id: str
    start_time_h: float
    end_time_h: float
    unresolved_variables: tuple[str, ...]


@dataclass(frozen=True)
class MeasurementRecommendation:
    """A selected measurement option and the evidence gaps it can address."""

    measurement_id: str
    label: str
    description: str
    context: MeasurementContext
    target_windows: tuple[MeasurementTarget, ...]
    target_variables: tuple[str, ...]
    affected_hypothesis_ids: tuple[str, ...]
    measurement_instances: int
    cost_per_measurement: float
    estimated_total_cost: float
    cost_unit: str
    turnaround_h: float


@dataclass(frozen=True)
class MeasurementPlanningWarning:
    """A planning limitation or unresolved evidence gap."""

    code: str
    message: str
    measurement_id: str | None = None
    hypothesis_id: str | None = None


@dataclass(frozen=True)
class MeasurementRecommendationResult:
    """Decision-support output from the measurement planner."""

    reference_batch_id: str
    current_batch_id: str
    action: DecisionAction
    reason: str
    context: MeasurementContext
    unresolved_targets: tuple[MeasurementTarget, ...]
    recommendations: tuple[MeasurementRecommendation, ...]
    uncovered_targets: tuple[MeasurementTarget, ...]
    estimated_total_cost: float
    cost_unit: str
    gap_coverage_fraction: float
    warnings: tuple[MeasurementPlanningWarning, ...]
    interpretation_note: str


INTERPRETATION_NOTE = (
    "Recommendations are based on configured evidence gaps and the supplied "
    "measurement catalogue. Coverage is not a probability or a quantified "
    "information-gain estimate. A qualified process engineer must confirm "
    "sampling feasibility, timing, methods, and any follow-up action."
)


def _validate_constraints(
    constraints: MeasurementConstraints,
) -> None:
    """Validate measurement-planning limits."""

    if not isinstance(constraints, MeasurementConstraints):
        raise MeasurementRecommendationError(
            "constraints must be a MeasurementConstraints instance."
        )

    if not isinstance(constraints.cost_unit, str) or not constraints.cost_unit.strip():
        raise MeasurementRecommendationError(
            "cost_unit must be a non-empty string."
        )

    if (
        not isinstance(constraints.context, str)
        or constraints.context not in SUPPORTED_CONTEXTS
    ):
        raise MeasurementRecommendationError(
            f"Unsupported measurement context: {constraints.context!r}."
        )

    if constraints.max_total_cost is not None:
        value = constraints.max_total_cost
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
            or value < 0
        ):
            raise MeasurementRecommendationError(
                "max_total_cost must be finite and non-negative."
            )

    if constraints.max_turnaround_h is not None:
        value = constraints.max_turnaround_h
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
            or value < 0
        ):
            raise MeasurementRecommendationError(
                "max_turnaround_h must be finite and non-negative."
            )

    maximum_instances = constraints.max_measurement_instances
    if (
        isinstance(maximum_instances, bool)
        or not isinstance(maximum_instances, int)
        or maximum_instances < 0
    ):
        raise MeasurementRecommendationError(
            "max_measurement_instances must be a non-negative integer."
        )


def _validate_options(
    options: Sequence[MeasurementOption],
    known_variables: set[str],
) -> None:
    """Validate a measurement catalogue and its variable mappings."""

    identifiers: set[str] = set()

    for option in options:
        if not isinstance(option, MeasurementOption):
            raise MeasurementRecommendationError(
                "Every catalogue entry must be a MeasurementOption."
            )

        if not isinstance(option.measurement_id, str) or not option.measurement_id.strip():
            raise MeasurementRecommendationError(
                "Every measurement option needs a non-empty measurement_id."
            )

        if option.measurement_id in identifiers:
            raise MeasurementRecommendationError(
                f"Duplicate measurement_id: {option.measurement_id!r}."
            )
        identifiers.add(option.measurement_id)

        if not isinstance(option.label, str) or not option.label.strip():
            raise MeasurementRecommendationError(
                f"Measurement {option.measurement_id!r} needs a label."
            )

        if not isinstance(option.description, str) or not option.description.strip():
            raise MeasurementRecommendationError(
                f"Measurement {option.measurement_id!r} needs a description."
            )

        if not isinstance(option.measures_variables, (tuple, list)) or not option.measures_variables:
            raise MeasurementRecommendationError(
                f"Measurement {option.measurement_id!r} must specify variables."
            )

        if any(
            not isinstance(variable, str) or not variable.strip()
            for variable in option.measures_variables
        ):
            raise MeasurementRecommendationError(
                f"Measurement {option.measurement_id!r} contains an invalid variable name."
            )

        if len(option.measures_variables) != len(set(option.measures_variables)):
            raise MeasurementRecommendationError(
                f"Measurement {option.measurement_id!r} contains duplicate variables."
            )

        if known_variables:
            unknown = set(option.measures_variables) - known_variables
            if unknown:
                raise MeasurementRecommendationError(
                    f"Measurement {option.measurement_id!r} references variables "
                    f"not present in the diagnostic assessment: {', '.join(sorted(unknown))}."
                )

        if (
            isinstance(option.cost_per_measurement, bool)
            or not isinstance(option.cost_per_measurement, (int, float))
            or not math.isfinite(option.cost_per_measurement)
            or option.cost_per_measurement < 0
        ):
            raise MeasurementRecommendationError(
                f"Measurement {option.measurement_id!r} cost must be finite and non-negative."
            )

        if (
            isinstance(option.turnaround_h, bool)
            or not isinstance(option.turnaround_h, (int, float))
            or not math.isfinite(option.turnaround_h)
            or option.turnaround_h < 0
        ):
            raise MeasurementRecommendationError(
                f"Measurement {option.measurement_id!r} turnaround must be finite and non-negative."
            )

        if not isinstance(option.available, bool):
            raise MeasurementRecommendationError(
                f"Measurement {option.measurement_id!r} availability must be boolean."
            )

        if not isinstance(option.contexts, (tuple, list)) or not option.contexts:
            raise MeasurementRecommendationError(
                f"Measurement {option.measurement_id!r} must specify at least one context."
            )

        if any(
            not isinstance(context, str) or context not in SUPPORTED_CONTEXTS
            for context in option.contexts
        ):
            raise MeasurementRecommendationError(
                f"Measurement {option.measurement_id!r} has an unsupported context."
            )


def _build_targets(
    assessment: DiagnosticAssessment,
) -> tuple[MeasurementTarget, ...]:
    """Extract variables classified as unobserved or ambiguous."""

    targets: list[MeasurementTarget] = []

    for hypothesis in assessment.hypotheses:
        unresolved = tuple(sorted(
            set(hypothesis.unobserved_variables)
            | set(hypothesis.ambiguous_variables)
        ))

        if not unresolved:
            continue

        targets.append(
            MeasurementTarget(
                hypothesis_id=hypothesis.hypothesis_id,
                pattern_id=hypothesis.pattern_id,
                start_time_h=hypothesis.start_time_h,
                end_time_h=hypothesis.end_time_h,
                unresolved_variables=unresolved,
            )
        )

    return tuple(targets)


def _target_requirements(
    targets: Sequence[MeasurementTarget],
) -> set[tuple[str, str]]:
    """Represent each hypothesis-variable gap as one planning requirement."""

    return {
        (target.hypothesis_id, variable)
        for target in targets
        for variable in target.unresolved_variables
    }


def _coverage_for_option(
    option: MeasurementOption,
    remaining: set[tuple[str, str]],
) -> set[tuple[str, str]]:
    """Return remaining gaps addressable by a measurement option."""

    measurable = set(option.measures_variables)
    return {
        (hypothesis_id, variable)
        for hypothesis_id, variable in remaining
        if variable in measurable
    }


def _recommendation_for_option(
    option: MeasurementOption,
    covered: set[tuple[str, str]],
    targets_by_id: Mapping[str, MeasurementTarget],
    constraints: MeasurementConstraints,
) -> MeasurementRecommendation:
    """Build a recommendation containing only gaps this option can address."""

    variables_by_hypothesis: dict[str, set[str]] = {}
    for hypothesis_id, variable in covered:
        variables_by_hypothesis.setdefault(hypothesis_id, set()).add(variable)

    target_windows = tuple(
        MeasurementTarget(
            hypothesis_id=hypothesis_id,
            pattern_id=targets_by_id[hypothesis_id].pattern_id,
            start_time_h=targets_by_id[hypothesis_id].start_time_h,
            end_time_h=targets_by_id[hypothesis_id].end_time_h,
            unresolved_variables=tuple(sorted(variables)),
        )
        for hypothesis_id, variables in sorted(variables_by_hypothesis.items())
    )

    instances = len(target_windows)
    estimated_cost = option.cost_per_measurement * instances

    target_variables = tuple(sorted({
        variable
        for _, variable in covered
    }))

    return MeasurementRecommendation(
        measurement_id=option.measurement_id,
        label=option.label,
        description=option.description,
        context=constraints.context,
        target_windows=target_windows,
        target_variables=target_variables,
        affected_hypothesis_ids=tuple(sorted(variables_by_hypothesis)),
        measurement_instances=instances,
        cost_per_measurement=option.cost_per_measurement,
        estimated_total_cost=estimated_cost,
        cost_unit=constraints.cost_unit,
        turnaround_h=option.turnaround_h,
    )


def recommend_measurements(
    assessment: DiagnosticAssessment,
    options: Sequence[MeasurementOption],
    constraints: MeasurementConstraints = MeasurementConstraints(),
    *,
    escalation_required: bool = False,
    escalation_reason: str | None = None,
) -> MeasurementRecommendationResult:
    """Recommend measurements for unresolved diagnostic evidence.

    The planner considers only variables marked unobserved or ambiguous in
    reported diagnostic hypotheses. Variables with valid data and no
    threshold-exceeding event are treated as observed, not as missing.

    Candidate options are selected greedily by newly covered evidence gaps
    per estimated cost. Zero-cost options are preferred when they add
    coverage. This is a transparent heuristic, not a globally optimal plan.

    For historical batch analysis, the default context is ``next_batch``:
    elapsed-time windows refer to comparable windows in a future batch, not
    retroactive measurements of a completed run. ``retained_sample`` must
    be explicitly configured when the required sample and analyte remain
    technically measurable.

    MEASURE means one or more configured options can address evidence gaps.
    WAIT means no additional targeted measurement is indicated by the
    configured pattern results. ESCALATE means unresolved gaps remain but
    no feasible configured option can address them, or an explicit
    escalation flag was supplied.
    """

    if not isinstance(assessment, DiagnosticAssessment):
        raise MeasurementRecommendationError(
            "assessment must be a DiagnosticAssessment instance."
        )

    _validate_constraints(constraints)

    if not isinstance(escalation_required, bool):
        raise MeasurementRecommendationError(
            "escalation_required must be boolean."
        )

    if escalation_required and (
        not isinstance(escalation_reason, str)
        or not escalation_reason.strip()
    ):
        raise MeasurementRecommendationError(
            "Provide escalation_reason when escalation_required is true."
        )

    if not isinstance(options, (tuple, list)):
        raise MeasurementRecommendationError(
            "options must be a sequence of MeasurementOption entries."
        )

    known_variables = {
        evidence.variable
        for hypothesis in assessment.hypotheses
        for evidence in hypothesis.evidence
    }
    _validate_options(options, known_variables)

    targets = _build_targets(assessment)
    requirements = _target_requirements(targets)
    total_requirement_count = len(requirements)

    warnings: list[MeasurementPlanningWarning] = []

    if escalation_required:
        return MeasurementRecommendationResult(
            reference_batch_id=assessment.reference_batch_id,
            current_batch_id=assessment.current_batch_id,
            action="ESCALATE",
            reason=escalation_reason.strip(),
            context=constraints.context,
            unresolved_targets=targets,
            recommendations=(),
            uncovered_targets=targets,
            estimated_total_cost=0.0,
            cost_unit=constraints.cost_unit,
            gap_coverage_fraction=0.0,
            warnings=tuple(warnings),
            interpretation_note=INTERPRETATION_NOTE,
        )

    if not requirements:
        if assessment.hypotheses:
            reason = (
                "The reported diagnostic windows have no unobserved or "
                "ambiguous configured signals. No additional targeted "
                "measurement is selected by this planner. Continue normal "
                "human review and the established sampling schedule."
            )
        else:
            reason = (
                "No configured diagnostic pattern window was identified. "
                "This planner cannot infer a measurement need from an "
                "absent pattern; review deviation and data-quality results "
                "separately."
            )

        return MeasurementRecommendationResult(
            reference_batch_id=assessment.reference_batch_id,
            current_batch_id=assessment.current_batch_id,
            action="WAIT",
            reason=reason,
            context=constraints.context,
            unresolved_targets=(),
            recommendations=(),
            uncovered_targets=(),
            estimated_total_cost=0.0,
            cost_unit=constraints.cost_unit,
            gap_coverage_fraction=1.0,
            warnings=tuple(warnings),
            interpretation_note=INTERPRETATION_NOTE,
        )

    targets_by_id = {target.hypothesis_id: target for target in targets}
    remaining = set(requirements)
    selected_ids: set[str] = set()
    recommendations: list[MeasurementRecommendation] = []
    total_cost = 0.0
    total_instances = 0

    eligible_options: list[MeasurementOption] = []

    for option in options:
        if not option.available:
            warnings.append(MeasurementPlanningWarning(
                code="measurement_unavailable",
                message=f"{option.label} is marked unavailable.",
                measurement_id=option.measurement_id,
            ))
            continue

        if constraints.context not in option.contexts:
            warnings.append(MeasurementPlanningWarning(
                code="context_not_supported",
                message=(
                    f"{option.label} is not configured for "
                    f"{constraints.context!r} use."
                ),
                measurement_id=option.measurement_id,
            ))
            continue

        if (
            constraints.max_turnaround_h is not None
            and option.turnaround_h > constraints.max_turnaround_h
        ):
            warnings.append(MeasurementPlanningWarning(
                code="turnaround_exceeds_limit",
                message=(
                    f"{option.label} turnaround of {option.turnaround_h:g} h "
                    f"exceeds the configured limit of "
                    f"{constraints.max_turnaround_h:g} h."
                ),
                measurement_id=option.measurement_id,
            ))
            continue

        if not _coverage_for_option(option, remaining):
            warnings.append(MeasurementPlanningWarning(
                code="no_matching_evidence_gap",
                message=(
                    f"{option.label} does not measure any currently "
                    "unobserved or ambiguous variable in the assessment."
                ),
                measurement_id=option.measurement_id,
            ))
            continue

        eligible_options.append(option)

    blocked_options: set[str] = set()

    if requirements and constraints.max_measurement_instances == 0:
        warnings.append(MeasurementPlanningWarning(
            code="measurement_instance_limit_zero",
            message=(
                "The configured maximum measurement instance count is zero; "
                "no physical measurement can be selected."
            ),
        ))

    while remaining and total_instances < constraints.max_measurement_instances:
        candidates: list[tuple[float, int, float, str, MeasurementOption, set[tuple[str, str]]]] = []

        for option in eligible_options:
            if option.measurement_id in selected_ids:
                continue

            covered = _coverage_for_option(option, remaining)
            if not covered:
                continue

            hypothesis_ids = {hypothesis_id for hypothesis_id, _ in covered}
            instances = len(hypothesis_ids)
            candidate_cost = option.cost_per_measurement * instances

            if total_instances + instances > constraints.max_measurement_instances:
                blocked_options.add(option.measurement_id)
                continue

            if (
                constraints.max_total_cost is not None
                and total_cost + candidate_cost > constraints.max_total_cost + 1e-12
            ):
                blocked_options.add(option.measurement_id)
                continue

            gain = len(covered)
            score = math.inf if candidate_cost == 0 else gain / candidate_cost
            candidates.append((
                -score,
                -gain,
                candidate_cost,
                option.measurement_id,
                option,
                covered,
            ))

        if not candidates:
            break

        candidates.sort(key=lambda item: item[:4])
        _, _, _, _, selected_option, covered = candidates[0]

        recommendation = _recommendation_for_option(
            selected_option,
            covered,
            targets_by_id,
            constraints,
        )

        recommendations.append(recommendation)
        selected_ids.add(selected_option.measurement_id)
        remaining.difference_update(covered)
        total_cost += recommendation.estimated_total_cost
        total_instances += recommendation.measurement_instances

    if blocked_options:
        for measurement_id in sorted(blocked_options):
            warnings.append(MeasurementPlanningWarning(
                code="planning_constraint_blocked_option",
                message=(
                    "The option could address remaining evidence gaps but "
                    "could not fit within the configured cost or measurement "
                    "instance limits."
                ),
                measurement_id=measurement_id,
            ))

    uncovered_targets: list[MeasurementTarget] = []
    for target in targets:
        unresolved_here = tuple(
            variable
            for variable in target.unresolved_variables
            if (target.hypothesis_id, variable) in remaining
        )
        if unresolved_here:
            uncovered_targets.append(MeasurementTarget(
                hypothesis_id=target.hypothesis_id,
                pattern_id=target.pattern_id,
                start_time_h=target.start_time_h,
                end_time_h=target.end_time_h,
                unresolved_variables=unresolved_here,
            ))

    covered_count = total_requirement_count - len(remaining)
    coverage_fraction = covered_count / total_requirement_count

    if recommendations:
        action: DecisionAction = "MEASURE"
        reason = (
            f"Selected {len(recommendations)} measurement option(s) covering "
            f"{covered_count} of {total_requirement_count} unresolved "
            "hypothesis-variable gap(s). Human review is required before "
            "scheduling or collecting measurements."
        )
        if uncovered_targets:
            warnings.append(MeasurementPlanningWarning(
                code="uncovered_evidence_gaps",
                message=(
                    f"{len(remaining)} evidence gap(s) remain uncovered. "
                    "Review the uncovered targets and consider escalation "
                    "or an expanded measurement catalogue."
                ),
            ))
    else:
        action = "ESCALATE"
        reason = (
            "Unobserved or ambiguous diagnostic evidence remains, but no "
            "configured measurement option is feasible within the supplied "
            "availability, context, turnaround, cost, and instance limits. "
            "A qualified engineer should review the unresolved evidence."
        )

    return MeasurementRecommendationResult(
        reference_batch_id=assessment.reference_batch_id,
        current_batch_id=assessment.current_batch_id,
        action=action,
        reason=reason,
        context=constraints.context,
        unresolved_targets=targets,
        recommendations=tuple(recommendations),
        uncovered_targets=tuple(uncovered_targets),
        estimated_total_cost=total_cost,
        cost_unit=constraints.cost_unit,
        gap_coverage_fraction=coverage_fraction,
        warnings=tuple(warnings),
        interpretation_note=INTERPRETATION_NOTE,
    )
