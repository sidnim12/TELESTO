# TELESTO — Fermentation Data Contract

## 1. Purpose

Define a standardized input format for historical
fed-batch microbial fermentation data.

TELESTO must support data exported from different
bioreactors and process-monitoring systems.

## 2. Input Format

Initial supported format: CSV.

One CSV file represents one fermentation batch.

Original uploaded data must remain unchanged.

## 3. Minimum Data Requirements

Every valid dataset must contain:

- An elapsed time column.
- At least one recognized numerical process variable.
- Explicit units for every variable requiring units.

The initial implementation supports one row per
time point.

## 4. Canonical Variables

| Canonical variable | Description | Standard unit |
|---|---|---|
| time_h | Elapsed process time | hours |
| biomass_g_L | Biomass concentration | g/L |
| substrate_g_L | Substrate concentration | g/L |
| product_g_L | Product concentration | g/L |
| pH | Acidity measurement | dimensionless |
| temperature_C | Process temperature | deg C |
| volume_L | Working volume | L |
| agitation_rpm | Agitation speed | RPM |
| feed_rate_L_h | Feed rate | L/h |

Dissolved oxygen must include an explicitly declared
unit, such as percent saturation or mg/L.

Aeration must include an explicitly declared unit.

Do not silently combine measurements with incompatible
units.

## 5. Column Mapping

Different facilities may use different column names.

Examples:

- Time, Elapsed Time, time_hours → time_h
- Biomass, Cell Density → biomass_g_L
- Glucose, Substrate → substrate_g_L
- Product, Penicillin → product_g_L
- DO, Dissolved Oxygen → dissolved_oxygen
- Temp, Temperature → temperature_C
- Reactor Volume → volume_L

Column aliases are suggestions, not guaranteed matches.

Users must be able to review and confirm mappings.

## 6. Metadata

Where available, capture:

- Batch identifier
- Organism
- Strain
- Product
- Reactor identifier
- Working volume
- Process scale
- Batch start time
- Recipe or protocol identifier
- Data source

Missing metadata must not be invented.

## 7. Validation Requirements

The ingestion layer must check:

- File readability.
- Required time column.
- At least one mapped process variable.
- Numeric conversion.
- Missing values.
- Non-finite values.
- Duplicate timestamps.
- Time ordering.
- Unit compatibility.
- Unexpected columns.

Validation errors must identify the affected
column and, where possible, the affected row.

Do not silently discard invalid measurements.

## 8. Data Integrity

- Preserve the original uploaded file.
- Keep a record of column mappings.
- Keep a record of unit conversions.
- Record validation warnings.
- Do not fabricate missing measurements.
- Distinguish missing observations from measured zero values.

## 9. Canonical Internal Representation

Each batch should contain:

- Batch metadata
- Time-series measurements
- Variable names
- Units
- Data quality information
- Original source information

The internal representation must be independent
of the original CSV column names.

## 10. Initial Scope Limitations

The initial ingestion module supports historical
single-batch CSV data.

The following are deferred:

- Real-time streaming
- Direct bioreactor connections
- Proprietary vendor integrations
- Automated process control
- Automatic diagnosis of biological causes

## 11. MVP Success Criteria

A user can provide a fermentation CSV, map its
columns, specify units, validate the data, and
receive a standardized batch representation
without losing the original measurements.
