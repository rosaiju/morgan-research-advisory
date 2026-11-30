"""Stage 3 Step 3: automatic filtering of the drafted course questions, then the 130-question set (30 dev / 100 test).

Filters, in order (rules written in DECISIONS.md before running):
 F1 drop pairs the drafter labelled general_knowledge = true; drop answers longer than 20 words;
 F2 support check by the SECOND judge (Qwen3.8-27B, the frozen Stage 2B judge server and settings gen.JUDGE_CFG:
    thinking on, effort low, temperature 0; per-candidate seed). Keep only SUPPORTED;
 F3 near-duplicates: question word sets (lower-case, alphanumeric, stop words removed) with Jaccard >= 0.5, or the same
    normalised answer from the same section -> keep the first in seeded order.
Selection: seeded (2026) round-robin over chapters for 130 questions, then a seeded 30 dev / 100 test split.
Human spot-check: 20 test questions at random (seed 2026) -> human_check/course_qa_spotcheck.csv.

    cd /tmp && /data/stage2b/venv/bin/python -I -B -W ignore step3_qfilter.py support   # GPU 1 (Qwen judge)
    cd /tmp && /data/stage2b/venv/bin/python -I -B -W ignore step3_qfilter.py select
"""
from __future__ import annotations

import csv
import json
import random
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import s3_common as S  # noqa: E402
import s3_gen  # noqa: E402

C, P, gen, R = S.C, S.P, S.gen, S.R
OUT = S.ROOT / "course_qa"
RAW = OUT / "candidates_raw.jsonl"
SUPPORT = OUT / "support_check.jsonl"
SEED = 2026
N_TOTAL, N_DEV = 130, 30
STOP = set("a an the of in on to for is are was were be by with and or what which how why when where does do our course textbook notes".split())

SUPPORT_PROMPT = """Below are a passage from a course textbook, a question, and a proposed reference answer.

Decide whether the proposed answer is correct according to the passage AND the passage states enough to answer the question (the answer is supported by the passage, not only by outside knowledge). Minor wording differences are fine.

Passage:
{passage}

Question: {question}
Proposed answer: {answer}

Reply with exactly one word on the last line: SUPPORTED or NOT_SUPPORTED."""


def candidates() -> list[dict]:
    meta = S.by_id(S.COURSE_INDEX / "passages_meta.jsonl", "id")
    out = []
    for r in S.read_jsonl(RAW):
        if not r.get("ok"):
            continue
        for k, p in enumerate(r["pairs"]):
            out.append({"cand_id": f"{r['passage_id']}#{k}", "passage_id": r["passage_id"], "section": meta[r["passage_id"]]["section"],
                        "source_file": meta[r["passage_id"]]["source_file"], "passage": meta[r["passage_id"]]["contents"], **p})
    return out


def f1(cands: list[dict]) -> list[dict]:
    return [c for c in cands if not c["general_knowledge"] and len(c["answer"].split()) <= 20]


def parse_support(text: str) -> bool | None:
    m = re.findall(r"\b(NOT_SUPPORTED|NOT SUPPORTED|SUPPORTED)\b", (text or "").upper())
    return None if not m else m[-1] == "SUPPORTED"


def support() -> None:
    cands = f1(candidates())
    done = {r["cand_id"] for r in S.read_jsonl(SUPPORT)}
    todo = [c for c in cands if c["cand_id"] not in done]
    S.log(f"support check: {len(todo)} of {len(cands)} to do")
    if not todo:
        return
    jm = S.QWEN
    cfg = {"sampling": gen.JUDGE_CFG["sampling"], "chat_template_kwargs": gen.JUDGE_CFG["chat_template_kwargs"]}
    with P.gpu_lock("stage3 step3 support check"):
        sm = R.ServerManager(OUT)
        try:
            for c in todo:
                if (S.ROOT / "PAUSE").exists():
                    return
                msgs = [{"role": "user", "content": SUPPORT_PROMPT.format(passage=c["passage"].split("\n", 1)[1], question=c["question"], answer=c["answer"])}]
                g = None
                for attempt in range(1, R.MAX_ATTEMPTS + 1):
                    srv = sm.ensure(jm)
                    if not sm.healthy():
                        srv = sm.restart("health check failed")
                    t0 = __import__("time").time()
                    try:
                        g = gen.generate(srv, cfg, msgs, C.item_seed(f"stage3-support|{c['cand_id']}"))
                    except Exception as e:  # noqa: BLE001
                        g = {"error": repr(e)[:500], "abort": None, "final_text": "", "reasoning_text": "", "wall_s": None}
                    if gen.raw_status(g) != "INFRA_ERROR":
                        break
                    sm.restart(f"support infra error {g.get('error') or g.get('abort')}")
                v = parse_support(g.get("final_text"))
                C.append_jsonl(SUPPORT, {"cand_id": c["cand_id"], "judge_model": jm, "supported": v, "parsed": v is not None,
                                         "final_text": g.get("final_text"), "seconds": g.get("wall_s"),
                                         "t_start_epoch": round(t0, 3), "completion_tokens": g.get("completion_tokens"), "ts": C.now()})
                S.log(f"support {c['cand_id']} -> {v} {g.get('wall_s')}s")
        finally:
            sm.stop()


def norm_words(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", s.lower()) if w not in STOP}


def f3(cands: list[dict], rng: random.Random) -> tuple[list[dict], list[dict]]:
    order = list(cands)
    rng.shuffle(order)
    kept, dropped = [], []
    for c in order:
        w = norm_words(c["question"])
        dup = None
        for k in kept:
            kw = norm_words(k["question"])
            jac = len(w & kw) / max(1, len(w | kw))
            same_ans = (k["section"] == c["section"] and " ".join(sorted(norm_words(k["answer"]))) == " ".join(sorted(norm_words(c["answer"]))))
            if jac >= 0.5 or same_ans:
                dup = k["cand_id"]
                break
        (dropped if dup else kept).append({**c, "dup_of": dup} if dup else c)
    return kept, dropped


def select() -> None:
    cands = candidates()
    c1 = f1(cands)
    sup = {r["cand_id"]: r for r in S.read_jsonl(SUPPORT)}
    missing = [c["cand_id"] for c in c1 if c["cand_id"] not in sup]
    if missing:
        raise SystemExit(f"{len(missing)} candidates have no support check yet")
    c2 = [c for c in c1 if sup[c["cand_id"]]["supported"] is True]
    rng = random.Random(SEED)
    c3, dups = f3(c2, rng)
    by_ch = defaultdict(list)
    for c in c3:
        by_ch[c["section"].split(".")[0]].append(c)
    chs = sorted(by_ch, key=int)
    for ch in chs:
        rng.shuffle(by_ch[ch])
    chosen = []
    while len(chosen) < N_TOTAL and any(by_ch[ch] for ch in chs):
        for ch in chs:
            if by_ch[ch] and len(chosen) < N_TOTAL:
                chosen.append(by_ch[ch].pop())
    if len(chosen) < N_TOTAL:
        S.note("DEVIATIONS.md", f"Step 3: only {len(chosen)} course questions survived the filters (target {N_TOTAL}).")
    rng.shuffle(chosen)
    n_dev = min(N_DEV, len(chosen) * 30 // 130)
    dev, test = chosen[:n_dev], chosen[n_dev:]
    for split, rows in (("dev", dev), ("test", test)):
        recs = []
        for k, c in enumerate(sorted(rows, key=lambda x: x["cand_id"])):
            recs.append({"id": f"course_qa/{split}/{k:03d}", "question": c["question"], "reference_answer": c["answer"],
                         "source_file": c["source_file"], "passage_id": c["passage_id"], "section": c["section"],
                         "cand_id": c["cand_id"], "split": split, "status": "needs human spot-check",
                         "drafted_by": S.API_MODELS["deepseek"], "support_check": "SUPPORTED by qwen3.8-27b (second judge)"})
        S.write_jsonl(OUT / f"course_qa_{split}.jsonl", recs, readonly=True)
        items = [S.make_item(r["id"], "course_qa", r["question"], r["reference_answer"], category=f"ch{r['section'].split('.')[0]}",
                             meta={"passage_id": r["passage_id"], "section": r["section"], "source_file": r["source_file"], "split": split})
                 for r in recs]
        S.write_jsonl(OUT / f"items_{split}.jsonl", items, readonly=True)
    test_recs = S.read_jsonl(OUT / "course_qa_test.jsonl")
    spot = random.Random(SEED).sample(test_recs, min(20, len(test_recs)))
    meta = S.by_id(S.COURSE_INDEX / "passages_meta.jsonl", "id")
    hc = S.ROOT / "human_check"
    with (hc / "course_qa_spotcheck.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["id", "question", "reference_answer", "source_passage_id", "source_passage_text",
                                          "auto_verdict", "human_verdict", "notes"])
        w.writeheader()
        for r in sorted(spot, key=lambda x: x["id"]):
            w.writerow({"id": r["id"], "question": r["question"], "reference_answer": r["reference_answer"],
                        "source_passage_id": r["passage_id"], "source_passage_text": meta[r["passage_id"]]["contents"],
                        "auto_verdict": "correct", "human_verdict": "", "notes": ""})
    info = {"drafted_pairs": len(cands), "after_F1": len(c1), "support_checked": len(sup),
            "support_unparsed": sum(1 for c in c1 if sup[c["cand_id"]]["supported"] is None),
            "after_F2_supported": len(c2), "near_duplicates_dropped": len(dups), "after_F3": len(c3),
            "chosen": len(chosen), "dev": len(dev), "test": len(test),
            "chapters_test": dict(sorted(defaultdict(int, {k: sum(1 for r in test if r["section"].split(".")[0] == k) for k in chs}).items(), key=lambda x: int(x[0]))),
            "files": {s: C.sha256_file(OUT / f"course_qa_{s}.jsonl") for s in ("dev", "test")},
            "items_sha256": {s: C.sha256_file(OUT / f"items_{s}.jsonl") for s in ("dev", "test")}}
    (OUT / "SELECTION_INFO.json").write_text(json.dumps(info, indent=1))
    print(json.dumps(info, indent=1))


if __name__ == "__main__":
    {"support": support, "select": select}[sys.argv[1]]()
