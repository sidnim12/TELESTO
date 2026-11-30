# TELESTO — MVP User Workflow

## 1. Primary User

A fermentation scientist or bioprocess engineer
working with fed-batch microbial fermentation.

## 2. Primary Use Case

Historical fermentation batch analysis.

An engineer wants to understand how a completed
fermentation batch behaved and whether it deviated
from an established reference batch.

## 3. User Journey

Step 1: Select a completed fermentation batch.

Step 2: Upload its process data as a CSV file.

Step 3: TELESTO validates the uploaded data:
- Column names
- Data types
- Units
- Missing values
- Duplicate timestamps
- Invalid numerical values

Step 4: TELESTO maps the data into a standardized
internal fermentation data model.

Step 5: Display process trajectories for:
- Biomass
- Substrate
- Penicillin
- Dissolved oxygen
- pH
- Temperature
- Volume

Step 6: Select a reference batch.

Step 7: Compare the current batch against the
reference trajectory.

Step 8: Identify unusual deviations and show:
- Variable affected
- Time interval
- Magnitude of deviation
- Supporting measurements
- Data quality limitations

Step 9: Present possible diagnostic hypotheses
only when supported by evidence.

Step 10: Generate a downloadable batch analysis report.

## 4. Initial Input Requirements

Required:
- Batch identifier
- Time column
- At least one measurable process variable
- Units for mapped variables

Optional process variables:
- Biomass
- Substrate
- Penicillin concentration
- Dissolved oxygen
- pH
- Temperature
- Volume
- Feed rate
- Aeration rate
- Agitation speed

The ingestion layer must support column mapping
because different facilities may export different schemas.

## 5. Initial System Outputs

- Batch overview
- Data quality report
- Process trajectory plots
- Reference batch comparison
- Deviation flags
- Evidence supporting each deviation
- Uncertainty and limitations
- Downloadable analysis report

## 6. Initial Intelligence Strategy

Start with transparent statistical methods
and reference-based trajectory comparisons.

Do not claim that a detected anomaly establishes
its physical cause.

Diagnostic hypotheses must be distinguished
from confirmed process causes.

## 7. Safety Boundaries

- Historical data analysis only.
- No automatic equipment control.
- No direct actuator commands.
- No unvalidated process interventions.
- Human review of all recommendations.
- Preserve original uploaded data.

## 8. Explicitly Out of Scope for MVP 1

- Real-time bioreactor control
- Autonomous PID or MPC tuning
- Reinforcement-learning control
- Automated root-cause certainty
- Production deployment
- Pharmaceutical or regulatory validation

## 9. Validation Strategy

Test using:
1. Synthetic fermentation datasets.
2. Reproducible IndPenSim batches.
3. Authorized historical industrial fermentation data.

Evaluate:
- Data ingestion correctness
- Data quality detection
- Trajectory accuracy
- Deviation detection performance
- Reproducibility
- Diagnostic calibration
- User usefulness

## 10. MVP 1 Success Condition

A bioprocess engineer can upload a completed
fermentation batch, compare it with a reference,
identify and inspect deviations, and obtain a
reproducible evidence-backed analysis report.
