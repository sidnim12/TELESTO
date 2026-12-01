# Historical Batch Investigation Workflow

## Purpose

`biocontrolos.workflows.historical_investigation` composes the existing TELESTO
modules into one reproducible workflow for comparing two completed
fermentation batches.

The stages are:

1. Load and validate each CSV using its own explicit column mapping and units.
2. Compare aligned batch trajectories over their shared valid time intervals.
3. Detect threshold-based deviation episodes using caller-supplied rules.
4. Assess configured, time-localized multi-variable diagnostic patterns.
5. Plan targeted measurements for unobserved or ambiguous evidence using a
   caller-supplied measurement catalogue and constraints.

The workflow returns every intermediate stage result and a normalized list
of warnings, so downstream applications do not have to discard provenance or
stage-specific diagnostics.

## Minimal usage

```python
from pathlib import Path

from biocontrolos.analysis import (
    DeviationRule,
    DiagnosticPattern,
    MeasurementConstraints,
    MeasurementOption,
)
from biocontrolos.workflows import (
    HistoricalInvestigationConfig,
    run_historical_investigation,
)

config = HistoricalInvestigationConfig(
    reference_csv=Path("data/reference_batch.csv"),
    current_csv=Path("data/current_batch.csv"),
    reference_column_mapping={
        "time_h": "Elapsed time (h)",
        "biomass_g_L": "Biomass (g/L)",
        "substrate_g_L": "Glucose (g/L)",
    },
    current_column_mapping={
        "time_h": "Time (h)",
        "biomass_g_L": "Cell density (g/L)",
        "substrate_g_L": "Residual glucose (g/L)",
    },
    reference_units={
        "time_h": "h",
        "biomass_g_L": "g/L",
        "substrate_g_L": "g/L",
    },
    current_units={
        "time_h": "h",
        "biomass_g_L": "g/L",
        "substrate_g_L": "g/L",
    },
    reference_metadata={"batch_id": "REFERENCE-001"},
    current_metadata={"batch_id": "CURRENT-014"},
    deviation_rules={
        "biomass_g_L": DeviationRule(0.2, 0.0, "negative"),
        "substrate_g_L": DeviationRule(0.5, 0.0, "positive"),
    },
    diagnostic_patterns=(
        DiagnosticPattern(
            pattern_id="low_biomass_high_substrate",
            title="Lower biomass with higher residual substrate",
            description="An observational trajectory signature.",
            expected_directions={
                "biomass_g_L": "negative",
                "substrate_g_L": "positive",
            },
            minimum_supporting_variables=2,
        ),
    ),
    measurement_options=(
        MeasurementOption(
            measurement_id="lab_panel_01",
            label="Configured lab panel",
            description="Example catalogue entry; replace with site data.",
            measures_variables=("dissolved_oxygen",),
            cost_per_measurement=25.0,
            turnaround_h=0.5,
            available=True,
            contexts=("next_batch",),
        ),
    ),
    measurement_constraints=MeasurementConstraints(
        cost_unit="site-defined units",
        max_total_cost=100.0,
        max_turnaround_h=2.0,
        max_measurement_instances=5,
        context="next_batch",
    ),
)

result = run_historical_investigation(config)

print(result.measurement_plan.action)
print(result.measurement_plan.reason)
for warning in result.warnings:
    print(warning.stage, warning.code, warning.message)
```

## Configuration rules

- Each CSV has its own `column_mapping` and `units` mapping. Both map canonical
  TELESTO variables to exact source headers and explicit source units.
- `time_h` must be mapped and have an explicit time unit.
- Threshold values must use the canonical output units created by ingestion.
- Rules, diagnostic patterns, and measurement options are explicit inputs;
  no universal fermentation thresholds or catalogue entries are invented.
- A measurement plan with context `next_batch` refers to a comparable future
  batch window. It is not a retroactive sample request for a completed run.
- `retained_sample` should be selected only when a real retained sample and
  technically valid assay are confirmed by the responsible team.
- `escalation_required=True` requires a non-empty `escalation_reason`.

## Returned result

`HistoricalInvestigationResult` contains:

- `reference_dataset` and `current_dataset`
- `comparison`
- `deviation_detection`
- `diagnostic_assessment`
- `measurement_plan`
- `warnings`, where every warning includes its originating `stage` and `code`

The workflow does not replace or flatten the original stage-level result
objects. Their detailed metrics and event/evidence structures remain
available to callers.

## Run the synthetic demonstration

From the repository root:

```powershell
python scripts/demo_historical_investigation.py
```

The example uses synthetic CSV fixtures, illustrative thresholds, and
illustrative catalogue values. It is a software integration demonstration,
not industrial process validation.

## Scope and safety

This workflow analyzes historical data only. It does not connect to a live
bioreactor, issue actuator commands, validate operating limits, prove root
causes, or authorize sampling. Diagnostic patterns are observational matches.
Measurement planning is a transparent evidence-gap coverage heuristic, not a
probability, Bayesian posterior, entropy calculation, or quantified
information-gain estimate. Qualified process personnel must validate data,
thresholds, sampling feasibility, methods, and any follow-up actions.
