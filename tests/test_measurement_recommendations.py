import pytest

from biocontrolos.analysis import (
    DiagnosticAssessment,
    DiagnosticEvidence,
    DiagnosticHypothesis,
    MeasurementConstraints,
    MeasurementOption,
    MeasurementRecommendationError,
    recommend_measurements,
)


def make_hypothesis(
    *,
    hypothesis_id="pattern:001",
    unobserved=("dissolved_oxygen",),
    ambiguous=(),
    supporting=("biomass_g_L", "substrate_g_L"),
):
    variables = (
        ("biomass_g_L", "g/L", "negative", "supporting"),
        ("substrate_g_L", "g/L", "positive", "supporting"),
        ("dissolved_oxygen", "% saturation", "positive", "unobserved"),
        ("pH", "1", "negative", "ambiguous"),
    )
    evidence = tuple(
        DiagnosticEvidence(
            variable=variable,
            unit=unit,
            expected_direction=direction,
            status=(
                "ambiguous" if variable in ambiguous
                else "unobserved" if variable in unobserved
                else "supporting" if variable in supporting
                else "no_qualifying_deviation"
            ),
            observed_direction=None,
            event_start_time_h=None,
            event_end_time_h=None,
            threshold=None,
            peak_deviation=None,
        )
        for variable, unit, direction, _ in variables
    )
    return DiagnosticHypothesis(
        hypothesis_id=hypothesis_id,
        pattern_id="pattern",
        title="Illustrative pattern",
        description="Synthetic diagnostic pattern for tests.",
        start_time_h=2.0,
        end_time_h=4.0,
        duration_h=2.0,
        supporting_variables=tuple(supporting),
        contradicting_variables=(),
        no_qualifying_deviation_variables=(),
        ambiguous_variables=tuple(ambiguous),
        unobserved_variables=tuple(unobserved),
        supporting_variable_count=len(supporting),
        contradicting_variable_count=0,
        total_signal_count=len(variables),
        observed_signal_count=len(variables) - len(unobserved),
        data_coverage_fraction=(len(variables) - len(unobserved)) / len(variables),
        evidence=evidence,
    )


def make_assessment(*hypotheses):
    return DiagnosticAssessment(
        reference_batch_id="REF-001",
        current_batch_id="CUR-001",
        assessed_patterns=tuple(h.pattern_id for h in hypotheses),
        hypotheses=tuple(hypotheses),
        warnings=(),
    )


def option(
    measurement_id="do_check",
    measures_variables=("dissolved_oxygen",),
    cost=10.0,
    turnaround=1.0,
    available=True,
    contexts=("next_batch",),
):
    return MeasurementOption(
        measurement_id=measurement_id,
        label=f"Measurement {measurement_id}",
        description="Illustrative measurement catalogue entry.",
        measures_variables=tuple(measures_variables),
        cost_per_measurement=cost,
        turnaround_h=turnaround,
        available=available,
        contexts=contexts,
    )


def test_recommends_measurement_for_unobserved_variable():
    assessment = make_assessment(make_hypothesis())

    result = recommend_measurements(
        assessment,
        [option()],
        MeasurementConstraints(cost_unit="credits"),
    )

    assert result.action == "MEASURE"
    assert len(result.recommendations) == 1
    assert result.recommendations[0].target_variables == ("dissolved_oxygen",)
    assert result.recommendations[0].context == "next_batch"
    assert result.estimated_total_cost == pytest.approx(10.0)
    assert result.gap_coverage_fraction == pytest.approx(1.0)
    assert result.uncovered_targets == ()


def test_waits_when_all_pattern_signals_are_observed():
    assessment = make_assessment(
        make_hypothesis(unobserved=(), ambiguous=())
    )

    result = recommend_measurements(assessment, [option()])

    assert result.action == "WAIT"
    assert result.recommendations == ()
    assert result.unresolved_targets == ()
    assert result.gap_coverage_fraction == pytest.approx(1.0)


def test_escalates_when_no_option_covers_unresolved_variable():
    assessment = make_assessment(make_hypothesis())

    result = recommend_measurements(
        assessment,
        [option(measurement_id="ph_check", measures_variables=("pH",))],
    )

    assert result.action == "ESCALATE"
    assert result.recommendations == ()
    assert result.uncovered_targets[0].unresolved_variables == (
        "dissolved_oxygen",
    )
    assert any(
        warning.code == "no_matching_evidence_gap"
        for warning in result.warnings
    )


def test_escalates_when_option_is_unavailable():
    assessment = make_assessment(make_hypothesis())

    result = recommend_measurements(
        assessment,
        [option(available=False)],
    )

    assert result.action == "ESCALATE"
    assert any(
        warning.code == "measurement_unavailable"
        for warning in result.warnings
    )


def test_escalates_when_turnaround_exceeds_configured_limit():
    assessment = make_assessment(make_hypothesis())

    result = recommend_measurements(
        assessment,
        [option(turnaround=8.0)],
        MeasurementConstraints(max_turnaround_h=2.0),
    )

    assert result.action == "ESCALATE"
    assert any(
        warning.code == "turnaround_exceeds_limit"
        for warning in result.warnings
    )


def test_escalates_when_cost_exceeds_configured_budget():
    assessment = make_assessment(make_hypothesis())

    result = recommend_measurements(
        assessment,
        [option(cost=50.0)],
        MeasurementConstraints(max_total_cost=20.0),
    )

    assert result.action == "ESCALATE"
    assert result.estimated_total_cost == pytest.approx(0.0)
    assert any(
        warning.code == "planning_constraint_blocked_option"
        for warning in result.warnings
    )


def test_one_panel_can_cover_multiple_unresolved_variables():
    assessment = make_assessment(
        make_hypothesis(
            unobserved=("dissolved_oxygen", "pH"),
            ambiguous=(),
        )
    )

    panel = option(
        measurement_id="multi_analyte_panel",
        measures_variables=("dissolved_oxygen", "pH"),
        cost=25.0,
    )

    result = recommend_measurements(
        assessment,
        [panel],
    )

    assert result.action == "MEASURE"
    recommendation = result.recommendations[0]
    assert recommendation.target_variables == ("dissolved_oxygen", "pH")
    assert recommendation.measurement_instances == 1
    assert recommendation.estimated_total_cost == pytest.approx(25.0)


def test_reports_partial_coverage_and_uncovered_gaps():
    assessment = make_assessment(
        make_hypothesis(
            unobserved=("dissolved_oxygen", "pH"),
            ambiguous=(),
        )
    )

    result = recommend_measurements(
        assessment,
        [option(measures_variables=("dissolved_oxygen",))],
    )

    assert result.action == "MEASURE"
    assert result.gap_coverage_fraction == pytest.approx(0.5)
    assert len(result.uncovered_targets) == 1
    assert result.uncovered_targets[0].unresolved_variables == ("pH",)
    assert any(
        warning.code == "uncovered_evidence_gaps"
        for warning in result.warnings
    )


def test_uses_ambiguous_variables_as_measurement_gaps():
    assessment = make_assessment(
        make_hypothesis(unobserved=(), ambiguous=("pH",))
    )

    result = recommend_measurements(
        assessment,
        [option(measures_variables=("pH",))],
    )

    assert result.action == "MEASURE"
    assert result.recommendations[0].target_variables == ("pH",)


def test_respects_measurement_context():
    assessment = make_assessment(make_hypothesis())

    retained_only = option(
        contexts=("retained_sample",),
    )

    result = recommend_measurements(
        assessment,
        [retained_only],
        MeasurementConstraints(context="next_batch"),
    )

    assert result.action == "ESCALATE"
    assert any(
        warning.code == "context_not_supported"
        for warning in result.warnings
    )


def test_explicit_escalation_overrides_measurement_options():
    assessment = make_assessment(make_hypothesis())

    result = recommend_measurements(
        assessment,
        [option()],
        escalation_required=True,
        escalation_reason="Engineer review required by site procedure.",
    )

    assert result.action == "ESCALATE"
    assert result.reason == "Engineer review required by site procedure."
    assert result.recommendations == ()


def test_rejects_duplicate_measurement_ids():
    assessment = make_assessment(make_hypothesis())

    with pytest.raises(MeasurementRecommendationError, match="Duplicate"):
        recommend_measurements(
            assessment,
            [option(), option()],
        )


def test_rejects_catalogue_variable_not_in_assessment():
    assessment = make_assessment(make_hypothesis())

    with pytest.raises(MeasurementRecommendationError, match="not present"):
        recommend_measurements(
            assessment,
            [option(measures_variables=("temperature_C",))],
        )


def test_rejects_negative_measurement_cost():
    assessment = make_assessment(make_hypothesis())

    with pytest.raises(MeasurementRecommendationError, match="cost must"):
        recommend_measurements(
            assessment,
            [option(cost=-1.0)],
        )


def test_rejects_negative_turnaround():
    assessment = make_assessment(make_hypothesis())

    with pytest.raises(MeasurementRecommendationError, match="turnaround must"):
        recommend_measurements(
            assessment,
            [option(turnaround=-1.0)],
        )


def test_rejects_invalid_constraints():
    assessment = make_assessment(make_hypothesis())

    with pytest.raises(MeasurementRecommendationError, match="max_total_cost"):
        recommend_measurements(
            assessment,
            [option()],
            MeasurementConstraints(max_total_cost=-1.0),
        )


def test_waits_when_no_pattern_was_reported():
    assessment = make_assessment()

    result = recommend_measurements(assessment, [])

    assert result.action == "WAIT"
    assert result.recommendations == ()
    assert "cannot infer a measurement need" in result.reason


def test_greedy_selection_prefers_more_gap_coverage_per_cost():
    assessment = make_assessment(
        make_hypothesis(
            unobserved=("dissolved_oxygen", "pH"),
            ambiguous=(),
        )
    )

    options = [
        option(
            measurement_id="oxygen_only",
            measures_variables=("dissolved_oxygen",),
            cost=12.0,
        ),
        option(
            measurement_id="panel",
            measures_variables=("dissolved_oxygen", "pH"),
            cost=15.0,
        ),
    ]

    result = recommend_measurements(
        assessment,
        options,
        MeasurementConstraints(cost_unit="credits"),
    )

    assert result.action == "MEASURE"
    assert len(result.recommendations) == 1
    assert result.recommendations[0].measurement_id == "panel"
    assert result.gap_coverage_fraction == pytest.approx(1.0)
