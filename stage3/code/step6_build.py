"""Stage 3 Step 6 (optional): grow HLE text and LiveCodeBench to 150 test items each (SimpleQA Verified already has 150
fresh items with every model in Stage 2G Phase B, so it is not rebuilt).

Test sets = the 40 HLE / 30 LCB panel items (subset_250) + new items built with the Stage 2B builder's own templates and
selection rules (build_items.py, imported read-only: hle() stratification over categories with seed '2026|hle_text';
LCB newest-first per difficulty, medium/hard), skipping every id already in the Stage 2B item file.
Two changes, both so that no earlier-stage file is touched: (1) the prompt-fit check uses the Stage 3 tokenizer servers
for Qwen3.8-27B and Ornith-1.5-35B-A3B (the models that answer in Stage 3) instead of Stage 2B's Qwen + Gemma servers,
which write their cache/logs into /data/stage2b; same limit rule (prompt <= n_ctx - max_tokens for each model);
(2) new LCB test files are written to /data/stage3/step6/lcb_tests and referenced by absolute path.
    cd /tmp && /data/stage2b/venv/bin/python -I -B -W ignore step6_build.py
"""
from __future__ import annotations

import json
import random
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import s3_common as S  # noqa: E402

sys.path.insert(0, "/data/morgan-stage2/local/stage2b")
import build_items as BI  # noqa: E402  (pure functions + templates; its Tok servers are never started)
import pandas as pd  # noqa: E402

C = S.C
OUT = S.ROOT / "step6"
N_NEW = {"hle_text": 110, "livecodebench": 120}
SEED = 2026


class _Fit:
    def __init__(self, T):
        self.T = T
        self.room = {m: S.prompt_room(m) for m in S.LOCAL_MODELS}
        self.skipped = defaultdict(list)

    def __call__(self, bench, cand):
        n = {m: self.T.count(m, cand["messages"]) for m in S.LOCAL_MODELS}
        cand["prompt_tokens"] = n
        if any(n[m] > self.room[m] for m in n):
            self.skipped[bench].append(cand["item_id"])
            return False
        return True


def existing() -> tuple[set, dict, set]:
    its = [json.loads(l) for l in Path(BI.C.ITEMS_FILE).read_text(encoding="utf-8").split("\n") if l.strip()]
    sub = json.loads((S.ROOT / "panel_root" / "subset_250.json").read_text())
    panel = set(sub["item_ids"])
    by = {i["item_id"]: i for i in its}
    return {i["item_id"] for i in its}, {b: [by[x] for x in sub["item_ids"] if by[x]["benchmark"] == b] for b in N_NEW}, panel


def new_hle(have: set) -> list[dict]:
    df = pd.read_parquet(BI.RAW / "cais__hle/data/test-00000-of-00001.parquet")
    df = df[df["image"].fillna("") == ""]
    pools = defaultdict(list)
    for _, r in df.iterrows():
        if f"hle_text/{r['id']}" in have:
            continue
        mc = r["answer_type"] == "multipleChoice"
        pools[r["category"]].append(BI.item("hle_text", r["id"], r["category"],
                                            [{"role": "system", "content": BI.HLE_SYSTEM}, {"role": "user", "content": r["question"]}],
                                            {"answer": r["answer"], "answer_type": r["answer_type"]},
                                            "letter_match_hle" if mc else "judge_hle", answer_type=r["answer_type"], raw_subject=r["raw_subject"]))
    return BI.stratified("hle_text", pools, N_NEW["hle_text"], random.Random(f"{SEED}|hle_text|stage3-step6"))


def new_lcb(have: set) -> list[dict]:
    rows = []
    for f in ["test.jsonl", "test2.jsonl", "test3.jsonl", "test4.jsonl", "test5.jsonl", "test6.jsonl"]:
        with open(BI.RAW / "livecodebench__code_generation_lite" / f, encoding="utf-8") as fh:
            for line in fh:
                r = json.loads(line)
                if r["difficulty"] in ("medium", "hard") and f"livecodebench/{r['question_id']}" not in have:
                    rows.append(r)
    out, tdir = [], OUT / "lcb_tests"
    tdir.mkdir(parents=True, exist_ok=True)
    for diff in ("medium", "hard"):
        cands = sorted([r for r in rows if r["difficulty"] == diff], key=lambda r: (r["contest_date"], r["question_id"]), reverse=True)
        n = 0
        for r in cands:
            msgs = [{"role": "system", "content": BI.LCB_SYSTEM}, {"role": "user", "content": BI.lcb_prompt(r["question_content"], r["starter_code"])}]
            c = BI.item("livecodebench", r["question_id"], diff, msgs, None, "lcb_tests", platform=r["platform"],
                        contest_date=r["contest_date"], title=r["question_title"], starter_code=r["starter_code"])
            if not BI.fits("livecodebench", c):
                continue
            t = BI.lcb_tests(r)
            tp = tdir / f"{r['question_id']}.json"
            tp.write_text(json.dumps(t), encoding="utf-8")
            c["reference"] = {"tests_file": str(tp), "tests_sha256": C.sha256_file(tp), "n_public": t["n_public"],
                              "n_private": t["n_private"], "testtype": t["testtype"], "timeout_s_per_test": 6}
            out.append(c)
            n += 1
            if n == N_NEW["livecodebench"] // 2:
                break
    return out


def finish(it: dict) -> dict:
    it = {k: v for k, v in it.items() if k != "prompt_tokens"}
    it["meta"] = {**it.get("meta", {}), "stage3": "step6 new"}
    if len(it["messages"]) == 1 and it["messages"][0]["role"] == "user":
        it["prompt"] = it["messages"][0]["content"]
    it["item_sha256"] = C.sha256_text(json.dumps({k: v for k, v in it.items() if k != "item_sha256"}, ensure_ascii=False, sort_keys=True))
    return it


def main() -> None:
    dest = OUT / "items_test.jsonl"
    if dest.exists():
        raise SystemExit(f"already built: {dest}")
    OUT.mkdir(parents=True, exist_ok=True)
    have, panel_items, _ = existing()
    with S.TokServers(S.LOCAL_MODELS) as T:
        fit = _Fit(T)
        BI.fits = fit
        hle_new = new_hle(have)
        lcb_new = new_lcb(have)
    new = [finish(i) for i in hle_new + lcb_new]
    items = panel_items["hle_text"] + panel_items["livecodebench"] + new
    ids = [i["item_id"] for i in items]
    assert len(ids) == len(set(ids))
    S.write_jsonl(dest, items, readonly=True)
    info = {"created": C.now(), "n": len(items), "by_benchmark": {b: sum(i["benchmark"] == b for i in items) for b in N_NEW},
            "new": {b: sum(i["benchmark"] == b for i in new) for b in N_NEW}, "panel": {b: len(v) for b, v in panel_items.items()},
            "skipped_too_long": {b: len(v) for b, v in fit.skipped.items()}, "items_sha256": C.sha256_file(dest),
            "simpleqa": "not rebuilt: Stage 2G Phase B already has 150 fresh SimpleQA Verified items answered by every model (/data/stage2g/runs/b_nosearch)"}
    (OUT / "BUILD_INFO.json").write_text(json.dumps(info, indent=1))
    print(json.dumps(info, indent=1))


if __name__ == "__main__":
    main()
