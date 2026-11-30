"""Stage 3 Step 4: rubric judging of TA answers by the existing two judges (gpt-oss-20b primary, Qwen3.8-27B second),
same judge servers and settings as judge_panel.JUDGES (gpt-oss-20b: reasoning effort low, T 0; Qwen: gen.JUDGE_CFG),
per-(answering model, item) seed. The judge sees the student question, the reference answer, the rubric points and the
model's FINAL answer only (never its reasoning or retrieved passages).

Output per judgment: points[k] (True/False), coverage = mean(points), verdict CORRECT/INCORRECT.
Debugging items: correctness is decided by the tests on the model's fix (ta_sandbox.grade_fix); the judges' rubric verdict
is used only when no runnable fix could be extracted ("grade by tests where possible")."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import s3_common as S  # noqa: E402
import judge_panel as JP  # noqa: E402

C, P, gen, R = S.C, S.P, S.gen, S.R

RUBRIC_PROMPT = """You are grading a teaching assistant's reply to a student's question in a data structures and algorithms course.

Student question:
{question}

Reference answer (written by the instructor):
{reference}

Rubric (key points a good reply should make):
{rubric}

Teaching assistant's reply:
{response}

For each rubric point, decide whether the reply makes that point (in any wording; it does not need to match the reference). Then decide whether the reply as a whole is CORRECT (it answers the question, makes the essential point(s), and contains no significant factual or technical error) or INCORRECT (it is wrong, misleading, misses the main point, or does not answer).

Reply in exactly this format and nothing else:
{lines}
VERDICT: CORRECT or INCORRECT"""


def judge_messages(ta: dict, response: str) -> list[dict]:
    rub = "\n".join(f"{k + 1}. {p}" for k, p in enumerate(ta["rubric"]))
    lines = "\n".join(f"POINT {k + 1}: YES or NO" for k in range(len(ta["rubric"])))
    return [{"role": "user", "content": RUBRIC_PROMPT.format(question=ta["question"], reference=ta["reference_answer"], rubric=rub,
                                                             response=response or "(empty reply)", lines=lines)}]


def parse(text: str, n_points: int) -> dict:
    t = (text or "").upper()
    pts = []
    for k in range(1, n_points + 1):
        m = re.findall(r"POINT\s*%d\s*[:\-]\s*\**\s*(YES|NO)\b" % k, t)
        pts.append(None if not m else m[-1] == "YES")
    v = re.findall(r"VERDICT\s*[:\-]\s*\**\s*(CORRECT|INCORRECT)\b", t)
    verdict = None if not v else v[-1] == "CORRECT"
    ok = verdict is not None and all(p is not None for p in pts)
    cov = None if any(p is None for p in pts) else sum(pts) / len(pts)
    return {"points": pts, "coverage": cov, "correct": verdict, "parsed": ok}


def raw_file(out: Path, jm: str) -> Path:
    return out / "judge" / f"rubric_{jm}_raw.jsonl"


def labels(out: Path) -> dict[tuple[str, str, str], dict]:
    """(judge_model, answering_model, item_id) -> last final record."""
    res = {}
    for jm in JP.JUDGES:
        for r in C.read_jsonl(raw_file(out, jm)):
            if r.get("final_attempt"):
                res[(jm, r["model"], r["item_id"])] = r
    return res


def pending(out: Path, answers: dict[str, list[dict]], ta: dict[str, dict], jm: str) -> list:
    have = {(m, i) for (j, m, i) in labels(out) if j == jm}
    return [(m, ta[r["item_id"]], r) for m, rs in answers.items() for r in rs
            if r["item_id"] in ta and (m, r["item_id"]) not in have and r.get("status", "OK") == "OK"]


def run(out: Path, answers: dict[str, list[dict]], ta: dict[str, dict]) -> int:
    n = 0
    (out / "judge").mkdir(parents=True, exist_ok=True)
    for jm, jcfg in JP.JUDGES.items():
        todo = pending(out, answers, ta, jm)
        S.log(f"rubric judge {jm}: {len(todo)} to do ({out.name})")
        if not todo:
            continue
        cfg = {"sampling": jcfg["sampling"], "chat_template_kwargs": jcfg["chat_template_kwargs"]}
        with P.gpu_lock(f"stage3 rubric judge {jm}"):
            sm = R.ServerManager(out / "judge")
            try:
                for model, it, r in todo:
                    if (S.ROOT / "PAUSE").exists() or S.should_yield():
                        return n
                    msgs = judge_messages(it, r.get("final_text") or "")
                    seed = C.item_seed(f"rubric|{model}|{it['ta_id']}")
                    for attempt in range(1, R.MAX_ATTEMPTS + 1):
                        srv = sm.ensure(jm)
                        if not sm.healthy():
                            srv = sm.restart("rubric judge health check failed")
                        try:
                            g = gen.generate(srv, cfg, msgs, seed)
                        except Exception as e:  # noqa: BLE001
                            g = {"error": repr(e)[:500], "abort": None, "finish_reason": None, "final_text": "", "reasoning_text": "", "wall_s": None}
                        infra = gen.raw_status(g) == "INFRA_ERROR"
                        lab = parse(g.get("final_text"), len(it["rubric"]))
                        C.append_jsonl(raw_file(out, jm), {"model": model, "item_id": it["ta_id"], "judge_model": jm, "judge_settings": jcfg,
                                                           "attempt": attempt, "final_attempt": (not infra) or attempt == R.MAX_ATTEMPTS,
                                                           "timestamp": C.now(), **lab, "final_text": g.get("final_text"),
                                                           "wall_s": g.get("wall_s"), "error": g.get("error"), "abort": g.get("abort")})
                        if not infra:
                            break
                        sm.restart(f"rubric judge infra error: {g.get('error') or g.get('abort')}")
                    n += 1
                    S.log(f"rubric[{jm}] {model} {it['ta_id']} correct={lab['correct']} cov={lab['coverage']} {g.get('wall_s')}s")
            finally:
                sm.stop()
    return n


PRIMARY = "gpt-oss-20b"
SECOND = "qwen3.8-27b"
