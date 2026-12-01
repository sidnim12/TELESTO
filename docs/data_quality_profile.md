# TELESTO — Data Quality and Missingness Profile

## 1. Purpose

The data-quality module provides a descriptive account of the completeness
and sampling structure of one historical fermentation dataset.

It helps users inspect data limitations before interpreting batch behaviour.

It does not assign a universal quality grade or certify that measurements
are biologically or operationally valid.

## 2. Inputs

The module accepts an ingested `FermentationDataset`.

It uses:
- Time points in hours
- Canonical process-variable names
- Standardized measurement values
- Explicit units
- Batch metadata
- Existing ingestion warnings

The original dataset and its source file are not modified.

## 3. Variable-level profile

Each variable profile includes:

- Number of rows
- Observed measurement count
- Missing measurement count
- Missing fraction
- Exact zero count
- Minimum and maximum observed values
- Mean and median observed values
- Population standard deviation
- First and last observed time
- Consecutive missing-value runs

Descriptive statistics are calculated only from observed values.

An all-missing variable has no minimum, maximum, mean, median, or standard
deviation. These values are represented as `None`, not zero.

Exact zero values are counted separately from missing values. A zero is not
automatically classified as invalid.

## 4. Dataset-level completeness

The profile includes:

- Total measurement cells
- Observed measurement cells
- Missing measurement cells
- Measurement completeness fraction
- Number of rows containing at least one missing measurement
- Fraction of rows containing at least one missing measurement

Measurement completeness is:

`observed measurement cells / total measurement cells`

Row missingness counts a row once even when several variables are missing
in that row.

## 5. Sampling profile

The profile reports:

- Number of consecutive sampling intervals
- Minimum interval
- Median interval
- Mean interval
- Maximum interval

An optional `maximum_gap_h` argument allows a caller to specify a review
threshold.

Only intervals strictly greater than that supplied threshold are listed
as flagged gaps.

The threshold is user-configured. TELESTO does not claim that one sampling
interval is universally appropriate for every fermentation process.

## 6. Findings

The initial implementation reports:

- `missing_measurements`
- `all_measurements_missing`
- `time_gap_exceeds_threshold`

Findings describe observable dataset properties. They do not explain why
data are missing or why a sampling gap occurred.

Original ingestion warnings are retained separately.

## 7. Validation

The profiler rejects:
- Empty time series
- Non-numeric or non-finite time values
- Duplicate or non-increasing time points
- Empty process-variable mappings
- Measurement arrays with incorrect lengths
- Missing unit metadata
- Non-numeric or non-finite observed measurements
- Invalid maximum-gap thresholds

It does not silently repair malformed datasets.

## 8. Scientific limitations

The module does not:
- Impute missing values
- Interpolate across missing values
- Infer sensor failure
- Infer the mechanism of missingness
- Determine whether a zero is physically plausible
- Apply universal operating limits
- Certify measurement accuracy
- Assign a probability of data validity
- Establish causal explanations

A qualified user must interpret the profile in the context of the
measurement method, reactor, organism, process, and data-acquisition system.

## 9. Example

Run:

`python scripts/demo_data_quality.py`

The example uses synthetic demonstration data and a caller-supplied
illustrative sampling-gap threshold.