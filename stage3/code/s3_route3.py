"""Stage 3 Step 5: the three-way router. The answering model itself classifies the question (thinking off, greedy, the Stage 2F
router call settings: 4 tokens, top-20 logprobs of the first token). Labels: COURSE -> course search, LOOKUP -> Wikipedia
search, REASON -> no search. P(label) = sum of first-token probabilities whose (stripped, upper-case) text is a non-empty
prefix of the label (the three labels start with different letters); unusable logprobs -> the reply word; unparseable ->
fall back to the frozen 2F decision (P(LOOKUP) >= 0.7 -> wiki, else none).
Candidate instructions and decision rules are compared on DEV only (Step 3 dev, Step 4 dev, SimpleQA dev); the winner is
frozen in ROUTER3_CONFIG.json before any Step 5 test item is routed."""
from __future__ import annotations

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import s3_common as S  # noqa: E402
import s3_search as SS  # noqa: E402

C, P, R = S.C, S.P, S.R
LABELS = {"COURSE": "course", "LOOKUP": "wiki", "REASON": "none"}

_LOOKUP = "LOOKUP if it asks for a specific fact (such as a name, date, number, place or event) that could simply be looked up in an encyclopedia."
_REASON_2F = "REASON if it must be worked out by reasoning, mathematics, solving a science problem, logic, or writing or reading code."
CANDIDATES = {
    "v1_course_first": "Classify the question below. Reply with only one word:\n"
                       "COURSE if it asks about something specific to our course materials (the course textbook or notes: their own code, figures, theorems, notation or examples).\n"
                       + _LOOKUP + "\n" + _REASON_2F + "\n\nQuestion:\n{question}",
    "v2_2f_plus_course": "Classify the question below. Reply with only one word:\n"
                         + _LOOKUP + "\n" + _REASON_2F + "\n"
                         "COURSE if it asks about something specific to our course materials (the course textbook or notes: their own code, figures, theorems, notation or examples).\n\nQuestion:\n{question}",
    "v3_ta_explicit": "You route a student's question for a data structures and algorithms course. Reply with only one word:\n"
                      "COURSE if answering needs the course's own textbook or notes (a specific figure, theorem, method name, code line or notation from them).\n"
                      "LOOKUP if it asks for a specific encyclopedia fact (a name, date, number, place or event) unrelated to the course materials.\n"
                      "REASON if it is a general concept, debugging, how-to or practice question that can be answered by reasoning alone.\n\nQuestion:\n{question}",
}
RULES = {"argmax": None, "course_ge_0.3": 0.3, "lookup_ge_0.7": "lookup0.7"}


def probs(top, text: str) -> dict | None:
    if top:
        acc = {k: 0.0 for k in LABELS}
        for t in top:
            tok = (t.get("token") or "").strip().upper()
            if not tok:
                continue
            for lab in LABELS:
                if lab.startswith(tok):
                    acc[lab] += math.exp(t["logprob"])
        z = sum(acc.values())
        if z > 0:
            return {k: v / z for k, v in acc.items()}
    w = (text or "").strip().upper()
    for lab in LABELS:
        if w.startswith(lab):
            return {k: float(k == lab) for k in LABELS}
    return None


def decide(p: dict | None, rule: str, class_p: float | None) -> str:
    if p is None:
        return "wiki" if (class_p or 0) >= 0.7 else "none"
    if rule == "course_ge_0.3" and p["COURSE"] >= 0.3:
        return "course"
    if rule == "lookup_ge_0.7":
        if p["LOOKUP"] >= 0.7:
            return "wiki"
        return "course" if p["COURSE"] >= p["REASON"] else "none"
    return LABELS[max(p, key=p.get)]


def run_calls(base: Path, model: str, its: list[dict], instructions: dict[str, str], tag: str = "route3") -> Path:
    """For each item and instruction name: the router call (seed 'route3|<name>|<id>'), resumable."""
    dest = base / tag / f"{model}.jsonl"
    dest.parent.mkdir(parents=True, exist_ok=True)
    done = {(r["item_id"], r["instruction"]) for r in C.read_jsonl(dest)}
    todo = [(i, n) for i in its for n in instructions if (i["item_id"], n) not in done]
    S.log(f"{tag} {model}: {len(todo)} router calls")
    if not todo:
        return dest
    bp = S.RT2D.benchmark_boilerplate()
    with P.gpu_lock(f"stage3 {tag} {model}"):
        sm = R.ServerManager(base / tag)
        try:
            for it, name in todo:
                if (S.ROOT / "PAUSE").exists():
                    return dest
                q = S.RT2D.query_text(it, bp)
                g = None
                for attempt in range(1, R.MAX_ATTEMPTS + 1):
                    srv = sm.ensure(model)
                    try:
                        g = SS.class_call(srv, [{"role": "user", "content": instructions[name].format(question=q)}],
                                          C.item_seed(f"route3|{name}|{it['item_id']}"))
                        break
                    except Exception as e:  # noqa: BLE001
                        if attempt == R.MAX_ATTEMPTS:
                            raise
                        sm.restart(f"route3 call error {e!r}"[:200])
                p = probs(g["top"], g["text"])
                C.append_jsonl(dest, {"item_id": it["item_id"], "model": model, "instruction": name, "text": g["text"], "top": g["top"],
                                      "p": p, "seconds": g["seconds"], "t_start_epoch": g["t_start_epoch"], "ts": C.now()})
        finally:
            sm.stop()
    return dest


def load_calls(base: Path, model: str, tag: str = "route3") -> dict[tuple[str, str], dict]:
    return {(r["item_id"], r["instruction"]): r for r in C.read_jsonl(base / tag / f"{model}.jsonl")}
