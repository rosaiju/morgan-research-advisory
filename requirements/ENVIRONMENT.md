# Environment (lab server, captured 2026-11-30)

| Component | Version |
|---|---|
| OS | Ubuntu 26.04 LTS, Linux 6.8.0-147 |
| GPU | NVIDIA RTX 4500 Ada, 24 GB (PCI index 1); 2 × T1000 8 GB (search models only) |
| NVIDIA driver / CUDA | 595.99.02 / 13.2 |
| llama.cpp (frozen) | build b11349, commit `fb4b2737a` (`/data/llama.cpp`) |
| llama.cpp (K2-Horizon only) | b11454 (`/data/llama.cpp-b11454`) |
| llama.cpp (speed-up tests only) | b12226 (Stage 2F/2G MTP and DFlash) |
| Java (Pyserini / Lucene BM25) | OpenJDK 21.0.13+9 (`/data/stage2d/jdk`) |
| Docker (code sandbox) | 29.1.3 |
| System Python (Stage 3 helper scripts) | 3.14.4 |

Python environments, with exact versions from `uv pip freeze`:

| File | Environment | Used for |
|---|---|---|
| `requirements-stage2b.txt` | `/data/stage2b/venv`, Python 3.13 | Harness: llama-server client, generation, scorers, judges, API callers, statistics |
| `requirements-stage2d-pyserini.txt` | `/data/stage2d/venv-pyserini`, Python 3.12 | BM25 (Pyserini), torch, sentence-transformers / transformers (bge models) |
| `requirements-stage2e.txt` | `/data/stage2e/venv`, Python 3.12 (layers the pyserini venv through a `.pth` file) | Dense search (faiss) + reranker |
| `../scoring/requirements-lock.txt` | `.venv-scoring` | Math-Verify, IFEval, BBEH scorers (Stage 1/2) |
| `../local/requirements-local-lock.txt` | `local/.venv` | Stage 1/2 harness |

To recreate one: `uv venv --python 3.13 venv && uv pip install --python venv/bin/python -r requirements-stage2b.txt`.

Model files are not in git. They are pinned by SHA-256 in `local/gguf_pins.json` and in each stage's
`MODEL_REGISTRY.json`.
