"""Stage 3 Step 5: mixed routing set and the three-way router.

Mixed TEST set (200, shuffled with seed 2026):
  50 from the Step 3 test set            label "course" (needs course search)
  50 fresh SimpleQA Verified questions   label "wiki"   (needs Wikipedia search); never used in any earlier stage
                                                          (ids found anywhere under /data/stage2* are excluded)
 100 from the Step 4 test set            label "none"   (no search needed), EXCEPT a TA item whose reference answer or rubric
                                                          refers to the course materials (course / textbook / lecture(s) / course or lecture notes /
                                                          Open Data Structures) -> "course". The rule and its result are saved.
Router DEV set (90): Step 3 dev (30, course), Step 4 dev (30, label rule as above), SimpleQA dev (30, seeded sample of the
  Stage 2D SimpleQA dev set, wiki). Instruction and decision rule chosen on dev only (balanced accuracy = mean per-class
  recall, averaged over the two local models; ties -> listed order), then frozen in ROUTER3_CONFIG.json.
End-to-end (test): per local model, each item's answer is taken from the condition the setup picks:
  router (frozen 3-way), never-search (none), always-wiki, always-course, perfect-label (the label's condition).
  Correctness: course / SimpleQA items = primary judge (SimpleQA grader); TA items = the Step 4 grading rule.
"""
from __future__ import annotations

import csv
import json
import random
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import s3_common as S  # noqa: E402
import s3_route3 as R3  # noqa: E402

C = S.C
BASE = S.ROOT / "step5"
SQ_CSV = Path("/data/stage2b/data/raw/google__simpleqa-verified/simpleqa_verified.csv")
SQ_DEV = Path("/data/stage2d/dev/dev_simpleqa_100.jsonl")
USED = S.ROOT / "simpleqa_used_ids.txt"
CONFIG = S.ROOT / "ROUTER3_CONFIG.json"
SEED = 2026
COURSE_WORDS = re.compile(r"\b(course|textbook|lectures?|course notes|lecture notes|open data structures)\b", re.I)
LABEL_RULE = ("course items (Step 3) -> course; fresh SimpleQA Verified -> wiki; TA items (Step 4) -> none, unless the reference "
              "answer or a rubric point matches /\\b(course|textbook|lectures?|course notes|lecture notes|open data structures)\\b/i -> course "
              "(a bare 'notes' is not counted: it matched only non-course uses, e.g. 'keep notes on patterns', when checked before the build)")
CODE = ["step5_run.py", "s3_route3.py", "s3_search.py", "s3_gen.py", "step3_run.py", "step4_run.py"]


def ta_label(r: dict) -> str:
    txt = r["reference_answer"] + " " + " ".join(r["rubric"])
    return "course" if COURSE_WORDS.search(txt) else "none"


def sq_fresh_rows() -> list[dict]:
    used = set(USED.read_text().split())
    dev_ids = {json.loads(l)["dev_id"] for l in SQ_DEV.read_text(encoding="utf-8").split("\n") if l.strip()}
    rows = list(csv.DictReader(SQ_CSV.open(encoding="utf-8")))
    return [r for r in rows if f"simpleqa_verified/{r['original_index']}" not in used | dev_ids]


def sq_item(iid: str, q: str, a: str, topic: str, atype: str, split: str) -> dict:
    return S.make_item(iid, "simpleqa_verified", q, a, category=topic, meta={"answer_type": atype, "split": split, "stage3": "step5 fresh"})


def build() -> dict:
    """Write the mixed test set, the router dev set and the fresh SimpleQA item files (needs Step 3 selection + Step 4 build)."""
    BASE.mkdir(parents=True, exist_ok=True)
    if (BASE / "BUILD_INFO.json").exists():
        return json.loads((BASE / "BUILD_INFO.json").read_text())
    rng = random.Random(SEED)
    s3_test = [r["item_id"] for r in S.read_jsonl(S.ROOT / "course_qa" / "items_test.jsonl")]
    s3_dev = [r["item_id"] for r in S.read_jsonl(S.ROOT / "course_qa" / "items_dev.jsonl")]
    ta = {r["ta_id"]: r for r in S.read_jsonl(S.ROOT / "ta" / "ta_items_all.jsonl")}
    ta_test = sorted(k for k, v in ta.items() if v["split"] == "test")
    ta_dev = sorted(k for k, v in ta.items() if v["split"] == "dev")
    fresh = sq_fresh_rows()
    fresh.sort(key=lambda r: int(r["original_index"]))
    rng.shuffle(fresh)
    sq_test = fresh[:50]
    devrows = [json.loads(l) for l in SQ_DEV.read_text(encoding="utf-8").split("\n") if l.strip()]
    rng.shuffle(devrows)
    sq_dev = devrows[:30]
    pick3 = sorted(rng.sample(sorted(s3_test), 50))
    pick4 = sorted(rng.sample(ta_test, 100))
    sq_test_items = [sq_item(f"simpleqa_verified/{r['original_index']}", r["problem"], r["answer"], r["topic"], r["answer_type"], "test") for r in sq_test]
    sq_dev_items = [sq_item(r["dev_id"], r["question"], r["answer"], r.get("topic", ""), r.get("answer_type", ""), "dev") for r in sq_dev]
    S.write_jsonl(BASE / "sq_items_test.jsonl", sq_test_items, readonly=True)
    S.write_jsonl(BASE / "sq_items_dev.jsonl", sq_dev_items, readonly=True)
    mixed = ([{"item_id": i, "source": "step3", "label": "course"} for i in pick3]
             + [{"item_id": i["item_id"], "source": "simpleqa", "label": "wiki"} for i in sq_test_items]
             + [{"item_id": i, "source": "step4", "label": ta_label(ta[i]), "ta_type": ta[i]["type"]} for i in pick4])
    rng.shuffle(mixed)
    dev = ([{"item_id": i, "source": "step3", "label": "course"} for i in s3_dev]
           + [{"item_id": i["item_id"], "source": "simpleqa", "label": "wiki"} for i in sq_dev_items]
           + [{"item_id": i, "source": "step4", "label": ta_label(ta[i]), "ta_type": ta[i]["type"]} for i in ta_dev])
    S.write_jsonl(BASE / "mixed_test.jsonl", mixed, readonly=True)
    S.write_jsonl(BASE / "router_dev.jsonl", dev, readonly=True)
    info = {"created": C.now(), "seed": SEED, "label_rule": LABEL_RULE,
            "test": {"n": len(mixed), "labels": {k: sum(r["label"] == k for r in mixed) for k in ("course", "wiki", "none")},
                     "sources": {k: sum(r["source"] == k for r in mixed) for k in ("step3", "simpleqa", "step4")},
                     "ta_relabelled_course": [r["item_id"] for r in mixed if r["source"] == "step4" and r["label"] == "course"]},
            "dev": {"n": len(dev), "labels": {k: sum(r["label"] == k for r in dev) for k in ("course", "wiki", "none")}},
            "simpleqa_pool": {"csv": str(SQ_CSV), "csv_sha256": C.sha256_file(SQ_CSV), "n_fresh": len(fresh), "used_ids_file": str(USED),
                              "n_used_excluded": len(USED.read_text().split())},
            "sha256": {p: C.sha256_file(BASE / p) for p in ("mixed_test.jsonl", "router_dev.jsonl", "sq_items_test.jsonl", "sq_items_dev.jsonl")}}
    (BASE / "BUILD_INFO.json").write_text(json.dumps(info, indent=1))
    (BASE / "LABELS_RULE.md").write_text("# Step 5 labels\n\nRule (fixed before any routing):\n\n" + LABEL_RULE + "\n\n"
                                          f"Test labels: {info['test']['labels']}. TA items relabelled course: {info['test']['ta_relabelled_course'] or 'none'}.\n")
    return info


def all_items() -> dict[str, dict]:
    """item_id -> panel item, across Step 3 (dev+test), Step 4 (dev+test) and the Step 5 SimpleQA files."""
    out = {}
    for p in [S.ROOT / "course_qa" / f"items_{s}.jsonl" for s in ("dev", "test")] + [S.ROOT / "ta" / f"items_{s}.jsonl" for s in ("dev", "test")] \
            + [BASE / f"sq_items_{s}.jsonl" for s in ("dev", "test")]:
        for r in S.read_jsonl(p):
            out[r["item_id"]] = r
    return out


def tune() -> dict:
    """Router calls on DEV for every candidate instruction (both local models), then pick instruction x rule."""
    dev = S.read_jsonl(BASE / "router_dev.jsonl")
    its = all_items()
    items = [its[r["item_id"]] for r in dev]
    for m in S.LOCAL_MODELS:
        R3.run_calls(BASE / "dev", m, items, R3.CANDIDATES)
    table = []
    for name in R3.CANDIDATES:
        for rule in R3.RULES:
            per_model = {}
            for m in S.LOCAL_MODELS:
                calls = R3.load_calls(BASE / "dev", m)
                rec = {}
                for lab in ("course", "wiki", "none"):
                    rows = [r for r in dev if r["label"] == lab]
                    ok = sum(R3.decide(calls[(r["item_id"], name)]["p"], rule, None) == lab for r in rows)
                    rec[lab] = ok / len(rows) if rows else float("nan")
                rec["balanced"] = sum(rec[k] for k in ("course", "wiki", "none") if rec[k] == rec[k]) / sum(1 for k in ("course", "wiki", "none") if rec[k] == rec[k])
                per_model[m] = rec
            table.append({"instruction": name, "rule": rule, "per_model": per_model,
                          "balanced_mean": sum(v["balanced"] for v in per_model.values()) / len(per_model)})
    best = max(table, key=lambda r: r["balanced_mean"])  # max keeps the first of ties (listed order)
    (BASE / "TUNING_DEV.json").write_text(json.dumps({"created": C.now(), "table": table, "best": best}, indent=1))
    return best


def freeze(best: dict) -> str:
    info = json.loads((BASE / "BUILD_INFO.json").read_text())
    cfg = {"frozen_at": C.now(), "instruction_name": best["instruction"], "instruction": R3.CANDIDATES[best["instruction"]],
           "rule": best["rule"], "dev_balanced_accuracy": best["balanced_mean"], "dev_per_model": best["per_model"],
           "tuning_file_sha256": C.sha256_file(BASE / "TUNING_DEV.json"), "labels": R3.LABELS,
           "call": "answering model itself; thinking off; greedy; 4 tokens; top-20 first-token logprobs; seed 'route3|<instruction>|<id>'",
           "fallback": "unparseable -> frozen 2F decision (P(LOOKUP) >= 0.7 -> wiki, else none)",
           "build_sha256": info["sha256"], "label_rule": LABEL_RULE}
    return S.freeze(CONFIG, cfg, CODE)


def sq_test_items() -> list[dict]:
    return S.read_jsonl(BASE / "sq_items_test.jsonl")


# ----------------------------------------------------------------------------- test phase

CONDS = ["none", "wiki", "course"]


def frozen() -> dict:
    cfg, _ = S.load_frozen(CONFIG)
    info = json.loads((BASE / "BUILD_INFO.json").read_text())
    for p, h in cfg["build_sha256"].items():
        assert C.sha256_file(BASE / p) == h == info["sha256"][p], f"{p} changed after the router freeze"
    return cfg


def route_test() -> bool:
    cfg = frozen()
    its = all_items()
    items = [its[r["item_id"]] for r in S.read_jsonl(BASE / "mixed_test.jsonl")]
    for m in S.LOCAL_MODELS:
        R3.run_calls(BASE / "test", m, items, {cfg["instruction_name"]: cfg["instruction"]})
        if (S.ROOT / "PAUSE").exists():
            return False
    return True


def sq_prep() -> bool:
    import s3_search as SS
    frozen()
    SS.prep(BASE / "sq_test", sq_test_items(), BASE / "sq_items_test.jsonl")
    return True


def sq_local() -> bool:
    import s3_gen
    import s3_search as SS
    frozen()
    its = sq_test_items()
    for m in S.LOCAL_MODELS:
        for cond in CONDS:
            if cond == "none":
                jobs = [(i, i["messages"]) for i in its]
                extra = lambda it, c=cond: {"condition": c}  # noqa: E731
            else:
                ret = SS.retrieval(BASE / "sq_test", m, cond)
                jobs = [(i, SS.messages_for(BASE / "sq_test", m, cond, i, ret)) for i in its]
                extra = lambda it, c=cond, r=ret: {"condition": c, "search_used": bool(r.get(it["item_id"], {}).get("passages")),  # noqa: E731
                                                   "passage_ids": r.get(it["item_id"], {}).get("passage_ids", [])}
            if not s3_gen.run_jobs(BASE / "sq_test" / "runs" / cond, m, jobs, label=f"step5 sq {cond}", extra=extra):
                return False
    return True


def sq_judge() -> bool:
    import s3_score
    its = {i["item_id"]: i for i in sq_test_items()}
    for cond in CONDS:
        out = BASE / "sq_test" / "runs" / cond
        if out.exists():
            s3_score.judge(out, its)
            s3_score.score(out, its)
        if (S.ROOT / "PAUSE").exists():
            return False
    return True


def correctness() -> tuple[dict, list[str]]:
    """{(model, cond, item_id): bool} for every mixed-set item, from the three sources; and the source files used."""
    import s3_score
    import step3_run as T3
    import step4_run as T4
    res, files = {}, []
    for cond in CONDS:
        for out in (T3.BASE / "test" / "runs" / cond, BASE / "sq_test" / "runs" / cond):
            if (out / "scored.jsonl").exists():
                files.append(str(out / "scored.jsonl"))
                for m, rows in s3_score.scored(out).items():
                    for i, r in rows.items():
                        res[(m, cond, i)] = bool(r.get("correct"))
    T4.grade_tests("test")
    for r in T4.scored_rows("test"):
        if r["correct"] is not None or r["grading"].startswith("unscorable"):
            res[(r["model"], r["condition"], r["item_id"])] = bool(r["correct"])
    files.append(str(T4.BASE / "test" / "runs" / "<cond>" / "{judge/rubric_*_raw.jsonl, tests_graded.jsonl}"))
    return res, files


def report() -> dict:
    import s3_stats as ST
    cfg = frozen()
    mixed = S.read_jsonl(BASE / "mixed_test.jsonl")
    corr, files = correctness()
    labs = ("course", "wiki", "none")
    out = {"router": {"instruction": cfg["instruction_name"], "rule": cfg["rule"]}, "files": files, "models": {}}
    md = ["# Stage 3 Step 5 — three-way router on the mixed set (200 test items)\n",
          f"Frozen router: `{cfg['instruction_name']}`, rule `{cfg['rule']}` (`ROUTER3_CONFIG.json`; dev balanced accuracy {100 * cfg['dev_balanced_accuracy']:.1f}%, "
          f"`step5/TUNING_DEV.json`). Labels: `step5/LABELS_RULE.md`. Sources: " + ", ".join(f"`{f}`" for f in files) + "\n"]
    fig = []
    for m in S.LOCAL_MODELS:
        calls = R3.load_calls(BASE / "test", m)
        dec = {r["item_id"]: R3.decide(calls[(r["item_id"], cfg["instruction_name"])]["p"], cfg["rule"], None) for r in mixed
               if (r["item_id"], cfg["instruction_name"]) in calls}
        conf = {a: {b: sum(1 for r in mixed if r["label"] == a and dec.get(r["item_id"]) == b) for b in labs} for a in labs}
        prec = {b: (conf[b][b] / s if (s := sum(conf[a][b] for a in labs)) else float("nan")) for b in labs}
        rec = {a: (conf[a][a] / s if (s := sum(conf[a].values())) else float("nan")) for a in labs}
        setups = {"router": lambda r: dec.get(r["item_id"]), "never-search": lambda r: "none", "always-wiki": lambda r: "wiki",
                  "always-course": lambda r: "course", "perfect-label": lambda r: r["label"]}
        vec, miss = {}, {}
        for sname, f in setups.items():
            v = []
            for r in mixed:
                c = f(r)
                k = (m, c, r["item_id"])
                if c is None or k not in corr:
                    miss[sname] = miss.get(sname, 0) + 1
                    v.append(False)  # missing answer counts as wrong (reported)
                else:
                    v.append(corr[k])
            vec[sname] = v
        accs = {s: ST.acc_row(v) for s, v in vec.items()}
        tests = ST.paired_rows([(f"router − {s}", vec["router"], vec[s]) for s in ("never-search", "always-wiki", "always-course", "perfect-label")])
        by_label = {s: {lab: ST.acc_row([x for x, r in zip(v, mixed) if r["label"] == lab]) for lab in labs} for s, v in vec.items()}
        out["models"][m] = {"confusion": conf, "precision": prec, "recall": rec, "accuracy": accs, "tests": tests, "missing": miss,
                            "by_label": by_label, "n_routed": len(dec)}
        for s, a in accs.items():
            fig.append({"model": m, "setup": s, **a})
        md += [f"## {m}\n", "Confusion matrix (rows = label, columns = router decision):\n", "| label \\ router | course | wiki | none | recall |", "|---|---|---|---|---|"]
        for a in labs:
            md.append(f"| {a} | " + " | ".join(str(conf[a][b]) for b in labs) + f" | {100 * rec[a]:.1f}% |")
        md.append("| precision | " + " | ".join(f"{100 * prec[b]:.1f}%" for b in labs) + " | |")
        md += ["", "End-to-end accuracy (Wilson 95% CI; missing answers count as wrong):\n", "| Setup | acc | 95% CI | course items | wiki items | none items | missing |", "|---|---|---|---|---|---|---|"]
        for s, a in accs.items():
            bl = by_label[s]
            md.append(f"| {s} | {100 * a['acc']:.1f} | [{100 * a['lo']:.1f}, {100 * a['hi']:.1f}] | " + " | ".join(f"{100 * bl[l]['acc']:.1f} (n={bl[l]['n']})" for l in labs)
                      + f" | {miss.get(s, 0)} |")
        md += ["", "Paired tests (bootstrap 95% CI, 10,000 resamples, seed 2026; exact McNemar; Holm over the 4 comparisons):\n",
               "| Comparison | diff (pts) | 95% CI | b10/b01 | p | Holm p |", "|---|---|---|---|---|---|"]
        for t in tests:
            md.append(f"| {t['label']} | {100 * t['diff']:+.1f} | [{100 * t['lo']:+.1f}, {100 * t['hi']:+.1f}] | {t['b10']}/{t['b01']} | {t['p']:.4f} | {t['holm_p']:.4f} |")
        md.append("")
    (S.ROOT / "reports").mkdir(exist_ok=True)
    (S.ROOT / "figure_data").mkdir(exist_ok=True)
    with (S.ROOT / "figure_data" / "step5_end_to_end.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["model", "setup", "k", "n", "acc", "lo", "hi"])
        w.writeheader()
        w.writerows(fig)
    (S.ROOT / "reports" / "STEP5_RESULTS.md").write_text("\n".join(md))
    (S.ROOT / "reports" / "STEP5_RESULTS.json").write_text(json.dumps(out, indent=1, default=str))
    spotcheck(cfg, mixed)
    return out


def spotcheck(cfg: dict, mixed: list[dict], n: int = 30) -> Path:
    dest = S.ROOT / "human_check" / "router_spotcheck.csv"
    if dest.exists():
        return dest
    its = all_items()
    calls = R3.load_calls(BASE / "test", S.QWEN)
    rng = random.Random(SEED)
    pick = rng.sample(mixed, n)
    with dest.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "model", "question", "label", "label_rule", "router_decision", "p_course", "p_lookup", "p_reason",
                    "router_correct_by_label", "human_label_ok", "human_verdict", "notes"])
        for r in pick:
            c = calls.get((r["item_id"], cfg["instruction_name"]))
            if not c:
                continue
            d = R3.decide(c["p"], cfg["rule"], None)
            p = c["p"] or {}
            w.writerow([r["item_id"], S.QWEN, its[r["item_id"]]["messages"][-1]["content"], r["label"], r["source"], d,
                        p.get("COURSE"), p.get("LOOKUP"), p.get("REASON"), "correct" if d == r["label"] else "incorrect", "", "", ""])
    return dest
