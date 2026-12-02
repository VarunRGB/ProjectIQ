# Judge v2 — J0-B, J0-C, J0-D, J0-E

## Purpose and scope

Freeze and measure the existing production Judge before changing grading behavior. J0-A is the previous three-report pilot and is retained unchanged. This package adds only benchmark infrastructure. It starts at the normalized EvidenceBundle boundary, uses the production Rubric/DecisionSet contracts, `assess`, `plan_batches`, `prepare`, `propose`, `recover_rejected`, the real Ollama client and lifecycle/telemetry functions. It does **not** run collection, actual student repositories, VM tests, or external research services. Synthetic evidence includes simulated normalized native provenance values solely to exercise grading policy. It is never an authentic receipt or an actual executed test.

## Corpus and references

70 synthetic scenarios, not 70 independently collected student submissions:

- 30 qualitative workloads: 6 report families (weak, adequate, strong, plainer equivalent), two evidence-order variants, a non-100-point custom-weighted rubric, functional contradiction, implementation quality and conflicting research metadata. Reports use shared structure with domain-specific details. Strong-versus-plain pairs are intended near-equivalents, not guaranteed semantic identity. Two strong cases have a second cold run.
- 12 exact-test controls: pass, fail, mixed, missing, skipped, unconfirmed, stale, duplicate, readiness, wrong scope, empty and extra nonselected tests.
- 8 reviewed-scenario / requirement-coverage controls: decisive, missing, ambiguous, partial, truncated and distinction between coverage and successful behavior.
- 10 precheck controls: missing/truncated text, evaluator-directed instructions, missing design/test/source evidence, readiness/demo-only runtime, absent/inconclusive research.
- 10 teacher-decision / weighting controls: zero, half, full, invalid or ineligible evidence, model/required exclusion, optional exclusion and weighted partial/full scoring.

Development/heldout split is by report family for the six report families. The remaining hand-authored controls use designated variants; holdout is not secret or independent. Do not tune against heldout during J1–J6. J0-C freezes authored bands and exact policy oracles BEFORE inference. Weak 0–.25, adequate .5–.75, strong .75–1 are hypotheses, not authoritative academic grades. Strict adjacent-level ranking counts ties and unavailable comparisons as not correct. Missing marks never become zero. Baseline shortcomings are findings, not an excuse to rewrite reference expectations. If a fixture is demonstrably invalid, preserve the original lock/result and explicitly version the correction before comparing future models.

## Reproducibility

Baseline production commit `8fdc715ffa887c4c69bd6377311d029af2ec9c9f`; J0-A checkpoint `430e30ecebe3e1bcdb76a716f9f8ec02c6af296b`. New source guard allows only the four additive files relative to J0-A. It checks tracked worktree and index, hidden flags, untracked relevant sources, and hashes of harness files. J0-A's original guard intentionally does not allow new files: do not rerun the original freeze or pilot after installing this package. Historical J0-A outputs remain unchanged. J0-B–E freezes a new corpus, source lock, configuration, package inventory and SHA-256s. Local hashes detect accidental corruption, not adversarial forgery. The full runner pins Llama 3.1 8B, 8192 context, 600s timeout, seed 42, original model digest and Ollama 0.40.19 from the archived pilot. If model or runtime version has changed, stop and report the mismatch rather than silently selecting a new baseline. Run in an idle dedicated local Ollama session. Do not pull/update the model during measurement. CPU load, thermal conditions and other applications still affect measurements.

## Windows acceptance procedure (repository root, activated venv)

```powershell
python -m pytest tests/test_judge_v2_j0.py tests/test_judge_v2_benchmark.py -q
$env:PROJECTIQ_MODEL = 'llama3.1:8b'
$env:PROJECTIQ_NUM_CTX = '8192'
$env:PROJECTIQ_TIMEOUT = '600'
$env:OLLAMA_URL = 'http://localhost:11434'
$tag = Get-Date -Format yyyyMMdd_HHmmssfff
$j0 = "outputs/judge_v2/j0full_$tag"
python -m scripts.judge_v2_benchmark freeze --out "$j0/freeze"
python -m scripts.judge_v2_benchmark verify --freeze "$j0/freeze"
python -m scripts.judge_v2_benchmark run --freeze "$j0/freeze" --out "$j0/controls" --mode controls
python -m scripts.judge_v2_benchmark qualify --freeze "$j0/freeze" --run "$j0/controls" --out "$j0/control_report"
python -m scripts.judge_v2_benchmark run --freeze "$j0/freeze" --out "$j0/preview" --mode preview
python -m scripts.judge_v2_benchmark qualify --freeze "$j0/freeze" --run "$j0/preview" --out "$j0/preview_report"
```

Check each exit code before continuing. Offline controls and all previews must pass before any live run. An unexpected baseline control failure is evidence to inspect, not a reason to edit the production Judge during J0. The preview performs no LLM inference and is not a score-quality test.

```powershell
ollama list
ollama ps
# If your own baseline model is loaded, stop it; do not unload other users' jobs.
ollama stop llama3.1:8b
python -m scripts.judge_v2_benchmark run --freeze "$j0/freeze" --out "$j0/live" --mode live
python -m scripts.judge_v2_benchmark qualify --freeze "$j0/freeze" --run "$j0/live" --out "$j0/live_report"
```

Live run has 72 jobs: 40 offline controls + 30 qualitative cases + two repeats. Four-criterion reports normally require more than one production batch; this is a substantial CPU inference workload. Do not run other agents, frontend or Ollama jobs in parallel. Optional `--max-cases 8` processes up to 8 previously unrecorded jobs and returns 3 for a partial run. Reissue the same command with same freeze and same output directory to resume; completed records are validated and skipped. Do not change source/config/environment/model in mid-run. Ctrl+C preserves a cancelled attempt separately, and resume retries only that unfinished case. Inference failure is recorded as completed failed case and stops the invocation; resuming continues other cases, never replaces failed data. The report will disclose failures. A hard process kill may leave `RUNNING.lock`; remove only after verifying no runner remains. Qualify can produce an incomplete report; use a new report output directory for subsequent qualification. `qualification.json` includes full denominators, coverage, band compliance, strict ranking, near-equivalence and repeat comparisons, flags, citation eligibility, timings, system RAM, model metrics and control failures. It revalidates saved decisions through the real deterministic scorer. It cannot establish academic accuracy. For quality changes after J0 use the preserved corpus and develop a versioned comparison runner; this baseline-specific source guard correctly rejects grading edits.

## Independent reference labeling (optional; not a synthetic accuracy claim)

The freeze creates `faculty_reference_template.csv`. Give reviewers the frozen rubric and fixture evidence, not model outputs or authored bands. Ask two or more faculty members to independently assign criterion fractions and rationales. Duplicate a row per reviewer with a distinct pseudonymous reviewer ID, numeric fraction, rationale, and semicolon-separated eligible evidence IDs. Keep completed labels separately from the original template. Do not create or infer reviewer IDs/marks on their behalf. Run `qualify ... --faculty-labels PATH` in a fresh output directory after the live run. Reports label coverage, reviewer range and mean absolute error on resolved, dual-rated synthetic criteria (separate from authored bands). No authentication or guarantee of reviewer independence. Real university readiness requires independent labels on representative authorized real submissions; that remains a later data acquisition/qualification gate.

## Results and acceptance

- J0-B/C: frozen corpus and reference rules pass shape/contract and split checks.
- J0-D: controls and preview fully recorded, and all 72 live job records present or incomplete explicitly disclosed. Each case records checksummed inputs and result, batch planning, diagnostics, actual decisions and assessment. A failed inference remains recorded. No automatic live run if an offline gate fails.
- J0-E: independently revalidated saved assessments, result hashes, release and telemetry checks; reports separate baseline weaknesses from infrastructure failures. `BASELINE_RECORDED_SYNTHETIC_ONLY` is not grading-quality PASS; it does not require the baseline to meet Judge v2 targets. `CONTROL_OR_INFRA_REVIEW_REQUIRED` or `INCOMPLETE` requires review. Faculty accuracy remains null without real labels. Preserve baseline artifacts in a ZIP outside Git. Do not commit student data, reports or generated outputs.
