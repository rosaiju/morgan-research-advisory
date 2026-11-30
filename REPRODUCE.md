# How to rerun each stage

Every stage froze its settings (SHA-256-hashed configs) before any test question ran, so a rerun is "run the same
entry point against the same frozen files". With the same GGUF, llama.cpp build, seed and settings on the same GPU,
the frozen build reproduces outputs byte for byte (checked in Stage 2F on 6 items). On other hardware, results
match only up to floating-point differences, and timings will differ.

## Where the code is

**Important for a public release:** only Stage 1, Stage 2 and Stage 3 code is in git.

| Stage | Code | In git? |
|---|---|---|
| Preparation, Stage 1 | `manifest/`, `scoring/`, `runner/`, `local/*.py` | yes |
| Stage 2 | `local/stage2/` | yes |
| Stage 2B, model panel, 2C, 2D, 2E | lab server `/data/morgan-stage2/local/{stage2b,stage2b_panel,stage2c,stage2d,stage2e}/` | **no** |
| Stage 2F, 2G, 2I | lab server `/data/stage2f/code/`, `/data/stage2g/code/`, `/data/stage2i/code/`; also inside `/data/stage2{f,g,i}-results.tar.gz` | **no** |
| Stage 3 | `stage3/code/` | yes |

Before going public, copy the Stage 2B–2I code into git (for example under `local/stage2b/` … `stage2i/`). Run
`stage3/code/step2_regex_scan.py` and gitleaks on it first (see `SECURITY_SCAN.md`).

## Shared setup (all stages)

1. **Benchmark data, items and answer keys** (git-ignored, re-downloaded and hash-checked):
   ```
   python manifest/fetch_evaluation_sources.py
   python manifest/generate_item_manifests.py
   python verify_all.py
   ```
2. **llama.cpp b11349** (commit `fb4b2737a`), built with CUDA. K2-Horizon needs b11454.
3. **Models:** Q4_K_M GGUFs (gpt-oss-20b: native MXFP4), downloaded and SHA-256-checked against
   `local/gguf_pins.json` and the panel `MODEL_REGISTRY.json`.
4. **Python environments:** `requirements/` (see `requirements/ENVIRONMENT.md`).
5. **API keys** (closed models only): in `/data/stage2b/.env`, never in git. Variable names are in
   `runner/.env.example`.
6. **Frozen server settings** (every local run): official chat template (`--jinja`), `-fa on`,
   `-ctk q8_0 -ctv q8_0`, 16,384 thinking + 2,048 answer tokens, context 23,552, per-item seed
   `sha256("Morgan-2026-09-29|"+item_id)`, one request at a time, GPU index 1.

## Per stage

| Stage | Entry point (lab server) | Frozen inputs | Output |
|---|---|---|---|
| Stage 1 | `local/run_local.py stage1`, then `local/score_local.py` | `local/STAGE1_APPROVED.json` | `local/runs/stage1-v2` |
| Stage 2 | `local/stage2/run_stage2.py` (resume: `resume_stage2.py`), then `local/score_local.py` and `local/analysis/paired_analysis.py` | `local/stage2/STAGE2_APPROVED_<host>.json` | `local/runs/stage2-<host>` |
| Stage 2B | `/data/stage2b/start_run.sh` → `stage2b/run_stage2b.py` | `/data/stage2b/data/frozen/` | `/data/stage2b/runs` |
| Model panel | `/data/stage2b-panel/start_run.sh` → `stage2b_panel/run_panel.py`; closed models via `stage2b/run_api.py` | `subset_250.json`, `MODEL_REGISTRY.json` | `/data/stage2b-panel/runs` |
| Stage 2C | `/data/stage2c/start_run.sh` → `stage2c/run_stage2c.py` | Stage 2 items | `/data/stage2c/runs` |
| Stage 2D | `/data/stage2d/start_run.sh` → `stage2d/run_stage2d.py` (index: `build_index.sh`, `chunk_wiki.py`) | `RETRIEVAL_CONFIG.json` (2D) | `/data/stage2d/runs` |
| Stage 2E | `/data/stage2e/start_run.sh` → `stage2e/run_stage2e.py` (dense index: `embed_wiki.py`, `build_faiss.py`) | `/data/stage2e/RETRIEVAL_CONFIG.json` | `/data/stage2e/runs` |
| Stage 2F | `/data/stage2f/start_run.sh` → `code/run_stage2f.py` | `ROUTER_CONFIG.json`, `PHASE2_CONFIG.json`, `PHASE4_CONFIG.json` | `/data/stage2f/runs` |
| Stage 2G | `start_run.sh` → `code/run_stage2g.py`; API: `start_api.sh` → `code/run_api_g.py` | `PHASE_{A..E}_CONFIG.json` | `/data/stage2g/runs` |
| Stage 2I | `code/gpu_step.py` (router study, mostly assembled from 2F answers) | `ROUTER_CONFIG_R{1,2,3}.json` | `/data/stage2i/` |
| Stage 3 | `stage3/code/` (see `stage3/code/README.md`) | `/data/stage3/PREREG.md` + `*_CONFIG.json` (+ `.sha256`) | `/data/stage3/` |

Every `*_CONFIG.json` has a `.sha256` next to it, and the runners refuse to start if the config or its hashed code
files changed. Each stage's `DECISIONS.md` (written before the data) and `DEVIATIONS.md` record every choice.

## Statistics (all stages from 2B)

Wilson 95% intervals for single accuracies. For paired comparisons: paired bootstrap 95% CI (10,000 resamples,
seed 2026) and exact McNemar, with Holm correction within each table.
