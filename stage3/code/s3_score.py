"""Judging + scoring of one Stage 3 run directory for any item set = Stage 2G g_score with the Stage 3 paths.
Judging is the panel's judge_panel.run, unchanged: official judge prompts (SimpleQA grader for short answers),
gpt-oss-20b primary + Qwen3.8-27B second (Qwen primary for gpt-oss-20b's own answers), reasoning effort low,
temperature 0, per-item judge seed. Judges see the item's question only (never passages). Scoring = score_panel_model.
A run directory holds <model>/raw.jsonl per answering model."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import s3_common as S  # noqa: E402
import judge_panel as JP  # noqa: E402
import score_panel as SP  # noqa: E402

C, P = S.C, S.P


def answers(out: Path, ids: set[str]) -> dict[str, list[dict]]:
    res = {}
    if not out.exists():
        return res
    for d in sorted(out.iterdir()):
        if d.is_dir() and d.name != "judge" and (d / "raw.jsonl").exists():
            seen, rs = set(), []
            for r in C.read_jsonl(d / "raw.jsonl"):
                if r.get("item_id") in ids and r["item_id"] not in seen:
                    seen.add(r["item_id"])
                    rs.append(r)
            if rs:
                res[d.name] = rs
    return res


def _no_import(out: Path) -> Path:
    dest = out / "judge" / "imported_stage2b.jsonl"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.exists() or dest.write_text("")
    return dest


class _patched:
    def __init__(self, items: dict):
        self.items = items

    def __enter__(self):
        self.old = (JP.answers, JP.import_stage2b, P.subset_items)
        ids = set(self.items)
        JP.answers = lambda out: answers(out, ids)
        JP.import_stage2b = _no_import
        P.subset_items = lambda: list(self.items.values())

    def __exit__(self, *a):
        JP.answers, JP.import_stage2b, P.subset_items = self.old


def n_pending(out: Path, items: dict) -> int:
    with _patched(items):
        return sum(len(JP.pending(out, jm)) for jm in JP.JUDGES)


def judge(out: Path, items: dict) -> int:
    if not out.exists() or n_pending(out, items) == 0:
        return 0
    with _patched(items):
        with P.gpu_lock(f"stage3 judge {out.name}"):
            return JP.run(out)


def score(out: Path, items: dict) -> Path | None:
    ans = answers(out, set(items))
    if not ans:
        return None
    lab = JP.labels(out)
    rows = []
    for model, rs in ans.items():
        rows += SP.score_panel_model(model, rs, items, lab)
    dest = out / "scored.jsonl"
    tmp = dest.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False, default=str) + "\n")
    os.replace(tmp, dest)
    (out / "SCORING_INFO.json").write_text(json.dumps(
        {"scored_at": C.now(), "n": len(rows), "models": sorted(ans), "primary_judge_rule": "gpt-oss-20b; Qwen3.8-27B for gpt-oss-20b's own answers"}, indent=1))
    return dest


def judge_and_score(out: Path, items: dict) -> Path | None:
    judge(out, items)
    return score(out, items)


def scored(out: Path) -> dict[str, dict[str, dict]]:
    res: dict = {}
    for r in C.read_jsonl(out / "scored.jsonl"):
        res.setdefault(r["model"], {})[r["item_id"]] = r
    return res


def judge_agreement(out: Path) -> dict[str, dict]:
    """Per answering model: n judged by both judges, agreement, Cohen's kappa (correct / incorrect)."""
    res = {}
    for model, rows in scored(out).items():
        pairs = []
        for r in rows.values():
            j = r.get("judges") or {}
            a, b = j.get("gpt-oss-20b"), j.get("qwen3.8-27b")
            if a and b and a.get("parsed") and b.get("parsed"):
                pairs.append((bool(a["correct"]), bool(b["correct"])))
        n = len(pairs)
        if not n:
            continue
        po = sum(x == y for x, y in pairs) / n
        pa = sum(x for x, _ in pairs) / n
        pb = sum(y for _, y in pairs) / n
        pe = pa * pb + (1 - pa) * (1 - pb)
        res[model] = {"n": n, "agreement": po, "kappa": (po - pe) / (1 - pe) if pe < 1 else float("nan")}
    return res
