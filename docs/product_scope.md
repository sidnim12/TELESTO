# TELESTO — Product Scope

## 1. Product Identity
Name: TELESTO Fermentation Intelligence

Vision:
An uncertainty-aware decision-support system for
understanding and improving biological manufacturing processes.

## 2. Initial Domain
Industrial microbial fermentation.

Initial process:
Fed-batch microbial fermentation.

Initial simulation environment:
IndPenSim.

## 3. Target Users
- Fermentation scientists
- Bioprocess engineers
- Process development teams
- Industrial biotechnology companies
- Contract Development and Manufacturing Organizations (CDMOs)

## 4. Problem We Solve
Bioprocess engineers need to understand fermentation
batch behaviour, identify process deviations, investigate
their causes, and decide what to do next.

TELESTO aims to turn process data into actionable,
evidence-backed decision support.

## 5. Minimum Viable Product (MVP)

1. Upload fermentation batch CSV data.
2. Visualize process trajectories.
3. Compare current and reference batches.
4. Detect abnormal process behaviour.
5. Identify possible causes of deviations.
6. Quantify uncertainty in diagnostic hypotheses.
7. Recommend additional measurements or experiments.
8. Generate batch analysis reports.

## 6. Core Intelligence

TELESTO should eventually decide whether to:

- CONTROL
- MEASURE
- EXPERIMENT
- WAIT
- ESCALATE

Recommendations must include supporting evidence
and uncertainty estimates.

## 7. Safety and Responsibility

- Decision support, not autonomous production control.
- Human approval for interventions.
- No unvalidated equipment or process recommendations.
- Simulation results must not be presented as real-world validation.

## 8. Initial Development Strategy

Stage 1: Historical batch analysis.
Stage 2: Batch comparison and anomaly detection.
Stage 3: Uncertainty-aware diagnostics.
Stage 4: Experiment and measurement recommendations.
Stage 5: Validated interactive process decision support.

## 9. Success Criteria

- Reproducible analysis.
- Reliable batch data ingestion.
- Detectable and explainable process deviations.
- Measurable diagnostic performance.
- Explicit uncertainty and limitations.
- Evaluation with authorized real-world process data.

## 10. Long-Term Vision

Develop an adaptive intelligence platform that helps
biological manufacturing teams understand changing
process dynamics and make better decisions under uncertainty.
