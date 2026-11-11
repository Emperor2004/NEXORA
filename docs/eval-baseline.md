# Evaluation Baseline

**Status: NOT ESTABLISHED.** This file is intentionally not a baseline report.

The Phase 0 replay harness is available, but this repository does not yet
contain the minimum 60 human-labeled gold cases stratified across ATS,
university, government, employer-site, and job-board/PDF sources. Existing
synthetic source/evidence fixtures validate internal consistency only; they
are not ground truth and are not used to claim extraction, eligibility, or risk
accuracy.

Do not claim an improvement delta or use a metric as a project baseline until
the maintainer has reviewed and supplied the labels, snapshots, and recorded
predictions for the required cases. The current harness writes deterministic
replay JSON/Markdown output and an additive `eval_runs` SQLite record. Its
normalization is NFKC, case folding, and whitespace folding; date and currency
formats are not automatically converted.

## Maintainer steps to establish the baseline

1. Capture and review public vacancy snapshots with
   `backend/scripts/snapshot_page.py --allow-network`; live access and source
   permissions remain `UNVERIFIED` until reviewed for each source.
2. Fill one `*.case.json` file per posting following
   `models/evaluations/gold/case.schema.json`. Human reviewers must supply the
   expected facts and labels. Use explicit `null` for unstated fields.
3. Include recorded predictions and evidence for replay. Do not add real
   candidate personal data or secrets to cases.
4. Reach at least 60 cases and all five source strata, then run
   `scripts/quality/run-eval.ps1` and review the generated report.
5. Replace this pending notice with the dated report, exact case-set version,
   metric definitions, results, and limitations. Preserve the original output
   artifact and record the evaluated commit.

No baseline metrics are reported here because the required human labels do not
exist yet.
