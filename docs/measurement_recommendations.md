# TELESTO — Measurement Recommendation Method

## 1. Purpose

The measurement planner translates unresolved diagnostic evidence into a
shortlist of candidate measurements from an engineer-maintained catalogue.
It is a decision-support component, not an autonomous sampling controller.

## 2. Which signals create a measurement target?

Only variables marked `unobserved` or `ambiguous` inside a reported
diagnostic hypothesis create measurement targets.

- `unobserved`: the variable was not analyzed or did not have valid paired
  data at the relevant time window.
- `ambiguous`: multiple overlapping events prevented a unique evidence
  classification.
- `no_qualifying_deviation`: valid data existed and no configured deviation
  event was active. This is observed evidence, not missing evidence.
- `supporting` and `contradicting`: observed threshold-exceedance evidence.

## 3. Measurement catalogue

Each option declares:

- A unique identifier, label, and description.
- Canonical variables it can measure.
- Cost per measurement session and the cost unit used by the plan.
- Expected turnaround time in hours.
- Availability.
- Applicable context: `next_batch` or `retained_sample`.

A multi-analyte option may cover multiple variables in one session. Costs,
availability, turnaround, and measurement mappings must be supplied by the
user or process engineering team; the software does not invent them.

## 4. Historical-batch context

The default context is `next_batch`. Time windows in the recommendation
refer to comparable elapsed-time windows in a future batch. They are not
instructions to measure a completed historical batch retroactively.

`retained_sample` can be used only when the required sample exists and the
analyte remains technically measurable. That feasibility must be confirmed
by a qualified person.

## 5. Selection method

The planner forms one requirement for each unresolved variable within each
reported hypothesis window. It selects configured options greedily by the
number of newly covered requirements per estimated cost. Zero-cost options
that add coverage are preferred. Tie-breaking is deterministic.

The planner applies user-supplied limits for total cost, turnaround time,
measurement instances, option availability, and context.

This is a transparent heuristic. It is not a globally optimal set-cover
solution and does not estimate entropy, Bayesian information gain, or
probability of resolving a diagnosis.

## 6. Decision outputs

- `MEASURE`: at least one feasible configured option can address an
  unresolved evidence target. Human approval is still required.
- `WAIT`: no configured unresolved target was found. This does not imply
  the process is safe or that no further investigation is needed.
- `ESCALATE`: unresolved evidence remains but no feasible configured option
  can address it, or the caller explicitly requires escalation.

Partial coverage is reported explicitly; uncovered targets are not hidden.

## 7. Safety and validation boundaries

- No process setpoints or actuator commands are generated.
- No universal fermentation thresholds are assumed.
- No diagnostic probability or causal certainty is generated.
- A measurement recommendation is not an instruction to alter the process.
- A qualified process engineer must validate method, timing, sample
  availability, cost, and follow-up before execution.
- Demonstration fixtures and catalogue values are synthetic/illustrative.

## 8. Validation plan

Unit tests cover missing and ambiguous targets, multi-analyte coverage,
partial coverage, availability, context, cost and turnaround constraints,
explicit escalation, deterministic option choice, and empty diagnostic
results. Further validation requires authorized process data and review by
bioprocess subject-matter experts.
