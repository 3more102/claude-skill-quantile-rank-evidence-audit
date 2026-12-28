# Manifest and evidence convention

UTF-8 JSON root exactly:

- `samples`: nonempty sequence of 1–10,000 signed decimal strings. Repetitions contribute repeated observations.
- `method`: `nearest-rank` or `type7`.
- `precision`: integer 0–8, required reported fractional digits.
- `rounding`: `half-up`, `half-even`, or `toward-zero`.
- `claims`: nonempty array of 1–1000 exact objects with `id`, `p`, `reported_quantile`, `lower_rank`, `upper_rank`, `lower_tie_first`, `lower_tie_last`, `upper_tie_first`, `upper_tie_last`.

IDs unique opaque ASCII 1–64 characters: letters digits underscore dot hyphen. Use non-sensitive IDs. Every sample is a finite decimal string (optional minus, 1–18 integer digits, optional . followed by1–8 digits). A non-null reported value follows the same grammar but permits up to19 integer digits to accommodate a rounding carry at the maximum sample magnitude. No leading zeroes other than zero, plus sign, exponent, percent sign, thousands separator, or whitespace. Negative zero is accepted and equals zero numerically; expected rounded zero is unsigned. `p` uses the same decimal grammar except minus is prohibited and value must lie in [0,1]. JSON numbers only admitted for precision and nonnull rank claims (strict integers, not bool/float); rank claim syntactic range1–10000. A positive claimed rank beyond the actual sample count but within bound is a contradiction, not malformed. Numeric report, rank, or tie field can be null to explicitly mark missing claimed evidence. Missing keys are malformed. File cap 1 MiB; duplicate JSON keys, unknown keys, and unsupported modes are rejected.

## Exact reference

Sort observations ascending, preserving duplicates. Let n be sample size, x_(r) the value at **one-based** rank r.

- Nearest-rank: r=max(1,ceil(n*p)); lower_rank=upper_rank=r. Interpolation weight 0. Thus p=0 explicitly selects the first sample in this convention and p=1 the last.
- Type7: h=1+(n−1)*p. lower_rank=floor(h), upper_rank=ceil(h), interpolation weight g=h−floor(h). Quantile = x_lower+(x_upper−x_lower)*g. At exact integer h both ranks coincide and g=0. Endpoints p=0,1 return first,last; singleton always rank1.

For each selected endpoint value, tie bounds are the first and last ranks of its **entire equal-value run** in the sorted sample. This includes ties written with different decimal scales and negative zero. If both endpoints have identical values their tie bounds coincide even when endpoint ranks differ. Ties do not authorize selecting arbitrary rank, changing sample multiplicities or changing interpolation method.

Round only the final exact rational quantile to the declared fractional precision. Half-up means tie away from zero, including negative values; half-even means ties to an even last retained digit; toward-zero truncates magnitude. A report's numeric equality and exact fractional digit count are checked separately. A syntactically valid reported number with wrong scale fails precision even if numerically equal. No float tolerance, smoothing or inferred rounding.

## Output and interpretation

Aggregate status FAIL if any claim contradicts any recorded field, otherwise REVIEW if any claim field is null, else PASS. INVALID for malformed, unreadable or unstable evidence with no partial assessment. Exit codes PASS=0, FAIL=1, REVIEW=2, INVALID=3.

Valid manifest output includes method, precision, rounding, sample_count, claim_count, counts of PASS/FAIL/REVIEW, and claims in original order. Per claim: id, original p string, status, reported_quantile, expected_quantile fixed-precision string, exact_quantile and interpolation_weight (reduced rational objects with numerator and denominator decimal strings), expected_ranks (6 integer rank/tie fields), missing_fields, mismatch_fields. Mismatch field values for reported quantity are `reported_quantile_precision` and/or `reported_quantile_value`; rank/tie names match input keys. Missing quantity uses `reported_quantile`. The expected values can guide a later human review but are not a replacement for missing recorded evidence.

This audits explicit order-statistic evidence, not confidence intervals, population inference, histogram/weighted/streaming approximations or validation of the sample collection process.

POSIX regular-file-only read: file bounded, nofollow/nonblock flags, before/open/after/final metadata identity and length checks. Leaf symlinks, directories, FIFOs rejected. This is not a filesystem sandbox or guarantee against privileged manipulation of ancestor paths. Only read user-admitted stable local files. Input is never modified; stdout emits calculated quantiles and claim metadata, not raw sample sequence. Do not share real results or IDs without permission.
