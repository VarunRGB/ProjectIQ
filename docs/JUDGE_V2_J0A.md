# Judge v2 J0-A — baseline anchor and calibration pilot

Baseline commit `8fdc715ffa887c4c69bd6377311d029af2ec9c9f`, tree `2cede7c80088cb09dbb413a354b02b363aa760cd`. Production grading code is unchanged. The three existing weak/moderate/strong reports exercise three qualitative criteria, for nine planned criterion results. The original calibration uses the MiniCollab hybrid subset and a single `propose` per report, not the faculty bridge's production batching. Its broad authored bands are not independent grading accuracy.

## Run from the repository root in the existing venv

```powershell
python -m pytest tests/test_judge_v2_j0.py -q
$tag = Get-Date -Format yyyyMMdd_HHmmssfff
$base = "outputs/judge_v2/j0a_$tag"
python -m scripts.judge_v2_j0 freeze --out "$base/freeze"
if ($LASTEXITCODE -ne 0) { throw 'Freeze failed' }
python -m scripts.judge_v2_j0 verify --freeze "$base/freeze"
if ($LASTEXITCODE -ne 0) { throw 'Verify failed' }
python -m scripts.judge_v2_j0 pilot --freeze "$base/freeze" --out "$base/preview" --preview
if ($LASTEXITCODE -ne 0) { throw 'Preview failed' }
```

Freeze records Git commit/tree/listing digest, Python/package versions, settings, and exact synthetic inputs/rubric/evidence bundles. Tracked source changes (except the three additions), unexpected untracked source, index flags that can hide changes, and configuration drift block comparison. This is a reproducibility guard, not a security sandbox; it does not authenticate an entire OS, Python environment or all ignored files. Output directories must not exist. Do not edit baseline inputs or overwrite historical outputs. Keep them locally and record their hashes for later comparisons.

## Live pilot, only after preview passes

Use a dedicated idle local Ollama server (no other runs, no other models loaded). Close unnecessary apps. Keep the same environment used to freeze. Do not pull/update the model between runs. `ollama ps` must show no loaded models. If your configured model is still loaded from your own earlier run, stop that model with `ollama stop llama3.1:8b`. No VM, real report, reference search, or frontend is required.

```powershell
ollama list
ollama ps
python -m scripts.judge_v2_j0 pilot --freeze "$base/freeze" --out "$base/live01" --live
$pilotExit = $LASTEXITCODE
Write-Host "Live pilot exit: $pilotExit"
```

A live run checks the model digest and server version before and after inference, captures the original calibration report and per-request metrics, uses the existing local telemetry sampler, and attempts model release. The pilot checks that the model identity is stable **within** a run; for later comparison require the same recorded identity across runs. System available RAM is global, and process-tree RSS excludes the independently running Ollama service. A nonzero exit may mean a valid baseline failure, not a broken benchmark. Preserve failure artifacts. If an output directory contains only `run_input.json`, it is an interrupted/incomplete run. Do not treat it as pass or overwrite it. Preview is not evidence of grading quality.

## What remains in J0

J0-B/C: build approximately 70 carefully labeled benchmark cases, separate development and held-out families, freeze expectations before inference, and obtain independent faculty annotations. J0-D/E: run the actual production batched Judge across those cases, measure deterministic correctness, evidence grounding, coverage, accuracy on independently labeled cases, ranking/repeatability, latency and memory. Keep the pilot separate from full acceptance. No target is met merely because the J0-A pilot passes.
