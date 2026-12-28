---
name: quantile-rank-evidence-audit
description: Verify reported sample quantiles, endpoint ranks, full tie bounds and declared decimal precision using exact rational nearest-rank or type-7 interpolation. Use for explicit finite unweighted sample evidence, not inferring quantile methods, weights or histogram values.
---

# Quantile rank evidence audit

1. Obtain the admitted finite sample sequence, exact p values, declared quantile method, rounding and precision, and recorded quantile/rank/tie claims. If the method or data is missing, ask; never guess a library default. Do not interpret p on a 0–100 percentage scale.
2. Read [the manifest contract](references/manifest.md). Preserve duplicate sample values and exact signed decimal strings. A missing recorded rank, tie bound or quantity is encoded as explicit null, not an invented candidate.
3. Run `python3 scripts/audit.py examples/pass.json` from the skill directory; replace the path with the admitted local evidence when appropriate. It is read-only, exact rational, and does not upload data.
4. Compare the reported value and declared ordinal ranks against the expected fields. Explain tied sample ranks using the complete 1-based tied interval, not a chosen original row. Review missing evidence separately from contradictions: any contradiction is FAIL, only missing claims is REVIEW, malformed input INVALID. Do not report a passing audit for either REVIEW or INVALID.
5. Do not rewrite claims or source samples automatically. This validates arithmetic and reported evidence under a declared method, not sample representativeness, distribution inference, confidence intervals, weighted quantiles, approximate sketches, or histogram reconstruction.

Exit codes: PASS 0, FAIL 1, REVIEW 2, INVALID 3. Keep real samples and derived results local unless sharing is explicitly authorized.
