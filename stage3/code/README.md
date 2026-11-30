# Stage 3 code

Everything here runs on the lab server against the frozen Stage 2 setup:
- llama.cpp b11349;
- Q4_K_M GGUFs pinned by SHA-256;
- official chat templates;
- `-fa on -ctk q8_0 -ctv q8_0`;
- 16,384 thinking + 2,048 answer tokens and a 23,552-token context;
- the Stage 2 seed rule;
- one request at a time.

The frozen Stage 2 harness (`panel_common`, `s2b_common`, `gen`, `judge_panel`, `score_panel`, the Stage 2E
retriever and the Stage 2F router) is imported read-only from `/data/morgan-stage2/local/` and `/data/stage2{e,f,g}/code`.
It is not copied here.

Results, logs and every frozen config live under `/data/stage3/`, which is not in git. Course materials, model
answers and benchmark items are never committed.

## Entry points

| What | Command (run from `/tmp`, Stage 2B venv unless noted) |
|---|---|
| Unattended runner: all GPU steps in order, resumable; Step 4+ steps yield the GPU to Step 3 | `run_stage3.py` (started by `/data/stage3/watchdog.sh` from cron) |
| Closed-model calls (one thread per provider, $40 global cap with reserve-then-settle ledger) | `s3_api.py step3 step4 step6` (started by the watchdog when `/data/stage3/API_TASKS` exists) |
| Step 1 human-check sample / agreement | `step1_sample.py`; `compute_agreement.py <csv>` (standard library only) |
| Step 2 secret scan | `step2_regex_scan.py` (+ gitleaks) |
| Step 3 course corpus / index | `course_corpus.py`; `course_index.py build` (`/data/stage2e/venv` for Pyserini/faiss parts) |
| Step 3 questions | `step3_qgen.py` (DeepSeek drafts) → `step3_qfilter.py support` → `step3_qfilter.py select` |
| Step 3 runs / report | `step3_run.py` (via the runner); `step3_report.py` |
| Step 4 items | `ta_items_*.py` (written from scratch) → `verify_ta.py` (buggy fails, fixed passes) → `step4_build.py` |
| Step 4 runs / report | `step4_run.py` (via the runner; rubric judge `s3_rubric.py`; test sandbox `ta_sandbox.py`); `step4_report.py` |
| Step 5 router / report | `step5_run.py` (via the runner; router `s3_route3.py`) |
| Step 6 (optional) | `step6_build.py`, `step6_run.py` |
| Step 7 energy | `/data/stage3/energy/power_logger.sh` (nvidia-smi, 1 s); `step7_energy.py` |
| Step 8 figures | `step8_figures.py` |

## Shared modules

- `s3_common.py`: paths, model metadata, freeze/load helpers and the API cost ledger with its cap guard.
- `s3_gen.py`: generation with TTFT/TTFA and wall-clock stamps (for energy).
- `s3_search.py` / `s3_retrieve.py`: aux calls, retrieval on the Wikipedia or course index, and the frozen gate/fit.
- `s3_score.py`: the panel judges + scoring.
- `s3_stats.py`: Wilson, paired bootstrap, exact McNemar, Holm.

## Pre-registration

Each experiment's plan is in `/data/stage3/PREREG.md`. Each one is frozen in `/data/stage3/STEP*_CONFIG.json` or
`ROUTER3_CONFIG.json` (read-only, with a `.sha256` file and code hashes) before any test item is answered.
`load_frozen` refuses to run if anything has changed.
