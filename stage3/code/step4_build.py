"""Stage 3 Step 4: assemble the 150 TA items (written from scratch; no student data), split 30 dev / 120 test
(10 dev per type, seeded 2026), write items in the panel format plus the human spot-check CSV.
Outputs under /data/stage3/ta/: ta_items_all.jsonl, ta_dev.jsonl, ta_test.jsonl, items_dev.jsonl, items_test.jsonl,
BUILD_INFO.json; /data/stage3/human_check/ta_spotcheck.csv is written later by step4_run.py (needs model answers)."""
import csv, hashlib, json, os, random, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ta_items_conceptual as TC
import ta_items_howto as TH
import ta_items_debug as TD
import s3_common as S

OUT = "/data/stage3/ta"
DEBUG_SUFFIX = "\n\nCan you explain what's wrong and show the corrected code?"


def prelude(it):
    """Helper classes (Node/TreeNode) the tests rely on, taken from the fixed code before the target function."""
    if it["lang"] != "python":
        return ""
    m = re.search(r"^def\s+%s\s*\(" % re.escape(it["func"]), it["fixed"], flags=re.M)
    head = it["fixed"][:m.start()] if m else ""
    return head.strip() if re.search(r"^class\s+(Node|TreeNode)\b", head, flags=re.M) else ""


def build():
    rows = []
    for k, (q, ref, rub) in enumerate(TC.C):
        rows.append({"ta_id": f"ta-con-{k:02d}", "type": "conceptual", "question": q, "reference_answer": ref, "rubric": rub})
    for k, (q, ref, rub) in enumerate(TH.H):
        rows.append({"ta_id": f"ta-how-{k:02d}", "type": "howto", "question": q, "reference_answer": ref, "rubric": rub})
    for k, it in enumerate(TD.D):
        fence = "python" if it["lang"] == "python" else "java"
        q = f"{it['ask']}\n\n```{fence}\n{it['buggy']}\n```{DEBUG_SUFFIX}"
        ref = f"Bug: {it['bug']}\n\nFixed code:\n```{fence}\n{it['fixed']}\n```"
        rows.append({"ta_id": f"ta-dbg-{k:02d}", "type": "debug", "question": q, "reference_answer": ref, "rubric": it["rubric"],
                     "lang": it["lang"], "func": it["func"], "bug": it["bug"], "buggy": it["buggy"], "fixed": it["fixed"],
                     "tests": it["tests"], "prelude": prelude(it)})
    assert len(rows) == 150 and len({r["ta_id"] for r in rows}) == 150
    assert all(2 <= len(r["rubric"]) <= 4 for r in rows)
    rng = random.Random(2026)
    split = {}
    for t in ("conceptual", "debug", "howto"):
        ids = sorted(r["ta_id"] for r in rows if r["type"] == t)
        rng.shuffle(ids)
        for i, x in enumerate(ids):
            split[x] = "dev" if i < 10 else "test"
    os.makedirs(OUT, exist_ok=True)
    for r in rows:
        r["split"] = split[r["ta_id"]]
        r["author"] = "Stage 3 agent (Claude Opus 5.5), written from scratch; no student messages"
        r["status"] = "needs human spot-check"
    def dump(p, rs):
        with open(p, "w") as f:
            for r in rs:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    dump(f"{OUT}/ta_items_all.jsonl", rows)
    info = {"n": len(rows), "by_type": {}, "split_seed": 2026, "dev_per_type": 10}
    for sp in ("dev", "test"):
        rs = [r for r in rows if r["split"] == sp]
        dump(f"{OUT}/ta_{sp}.jsonl", rs)
        items = [S.make_item(r["ta_id"], "ta_" + r["type"], r["question"], r["reference_answer"], r["type"],
                             "ta_tests" if r["type"] == "debug" else "ta_rubric", {"ta_id": r["ta_id"], "split": sp})
                 for r in rs]
        dump(f"{OUT}/items_{sp}.jsonl", items)
        info[sp] = len(rs)
    for t in ("conceptual", "debug", "howto"):
        info["by_type"][t] = {sp: sum(1 for r in rows if r["type"] == t and r["split"] == sp) for sp in ("dev", "test")}
    for p in ("ta_items_all.jsonl", "ta_dev.jsonl", "ta_test.jsonl", "items_dev.jsonl", "items_test.jsonl"):
        info.setdefault("sha256", {})[p] = hashlib.sha256(open(f"{OUT}/{p}", "rb").read()).hexdigest()
    json.dump(info, open(f"{OUT}/BUILD_INFO.json", "w"), indent=1)
    print(json.dumps(info, indent=1))


if __name__ == "__main__":
    build()
