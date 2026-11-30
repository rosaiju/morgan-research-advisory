"""Stage 3 Step 6 (optional, "if time allows"): HLE text and LiveCodeBench grown to 150 test items each.

Answers:
  seed 1 (Stage 2 seed rule on the item id): Ornith + Qwen on the NEW items; the 40 HLE / 30 LCB panel items reuse the
          existing Stage 2 panel answers of the same frozen setup and seed rule (scored rows read from
          /data/stage2b-panel/runs/scored.jsonl and /data/stage2g/runs/c_panel/scored.jsonl, unchanged);
  seeds 2, 3 (seed = item_seed('<id>|stage3-seed<k>')): Qwen on all 150 + 150;
  closed models: the NEW items, frozen Stage 2G settings, within the $40 cap (panel items reuse Stage 2 answers).
No search, no self-testing: the plain frozen Stage 2 setup, so the result is comparable with the panel.
GPU work for Step 6 stops at DEADLINE_UTC (pre-registered); the report uses what finished, paired on common items.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import s3_common as S  # noqa: E402
import s3_gen  # noqa: E402
import s3_score  # noqa: E402

C = S.C
BASE = S.ROOT / "step6"
CONFIG = S.ROOT / "STEP6_CONFIG.json"
DEADLINE_UTC = "2026-12-10T00:00:00+00:00"
PANEL_SCORED = [Path("/data/stage2b-panel/runs/scored.jsonl"), Path("/data/stage2g/runs/c_panel/scored.jsonl")]
CODE = ["step6_run.py", "step6_build.py", "s3_gen.py", "s3_score.py"]


def past_deadline() -> bool:
    return datetime.now(timezone.utc) >= datetime.fromisoformat(DEADLINE_UTC)


def items(which: str = "all") -> list[dict]:
    f = BASE / "items_test.jsonl"
    if CONFIG.exists():
        cfg, _ = S.load_frozen(CONFIG)
        assert C.sha256_file(f) == cfg["items_sha256"], "step6 items changed after the freeze"
    its = C.load_items(f)
    if which == "new":
        return [i for i in its if (i.get("meta") or {}).get("stage3") == "step6 new"]
    return its


def freeze() -> str:
    info = json.loads((BASE / "BUILD_INFO.json").read_text())
    cfg = {"frozen_at": C.now(), "items_sha256": info["items_sha256"], "build": info, "deadline_utc": DEADLINE_UTC,
           "seeds": {"1": "Stage 2 item seed rule (panel items: existing Stage 2 answers reused)", "2": "item_seed('<id>|stage3-seed2')", "3": "item_seed('<id>|stage3-seed3')"},
           "local": {"ornith": "seed 1, new items", "qwen": "seed 1 new items; seeds 2-3 all items"},
           "closed": "new items, frozen Stage 2G settings, within the cap; panel items reuse Stage 2 answers",
           "panel_scored_sources": {str(p): C.sha256_file(p) for p in PANEL_SCORED}, "setup": "frozen Stage 2 setup, no search, no self-testing"}
    return S.freeze(CONFIG, cfg, CODE)


def seed_fn(k: int):
    if k == 1:
        return s3_gen.original_seed
    return lambda iid: C.item_seed(f"{iid}|stage3-seed{k}")


def step_local(model: str, seed: int) -> bool:
    if past_deadline():
        S.note("DEVIATIONS.md", f"Step 6: GPU deadline {DEADLINE_UTC} reached before {model} seed {seed}; skipped.")
        return True
    S.load_frozen(CONFIG)
    its = items("new" if seed == 1 else "all")
    out = BASE / "runs" / f"seed{seed}"
    return s3_gen.run_jobs(out, model, [(i, i["messages"]) for i in its], label=f"step6 seed{seed}", seed_fn=seed_fn(seed),
                           extra=lambda it: {"condition": f"seed{seed}"})


def step_judge() -> bool:
    its = {i["item_id"]: i for i in items()}
    for d in sorted((BASE / "runs").glob("seed*")):
        s3_score.judge(d, its)
        s3_score.score(d, its)
        if (S.ROOT / "PAUSE").exists():
            return False
    return True


def api_jobs(provider: str):
    if not CONFIG.exists():
        return [(BASE / "runs" / "seed1", None)]
    return [(BASE / "runs" / "seed1", [(i, i["messages"]) for i in items("new")])]


def panel_rows() -> dict[tuple[str, str], bool]:
    """(model, item_id) -> correct for the panel items, from the unchanged Stage 2 scored files."""
    ids = {i["item_id"] for i in items() if (i.get("meta") or {}).get("stage3") != "step6 new"}
    out = {}
    for p in PANEL_SCORED:
        for r in C.read_jsonl(p):
            if r["item_id"] in ids:
                out[(r["model"], r["item_id"])] = bool(r.get("correct"))
    return out
