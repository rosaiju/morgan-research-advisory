"""Stage 3 Step 3: draft course-specific question candidates from the course passages with ONE closed model
(DeepSeek V4 Pro, frozen Stage 2G settings), then filter automatically (step3_qfilter.py).

Passage pool: every course passage with >= 120 words (short tails carry little). Seeded (2026) round-robin over book
sections so every chapter is covered, up to N_PASSAGES passages; one call per passage asking for up to 2 question /
answer pairs in JSON. The drafter also labels each pair "general_knowledge": true if a well-read person could answer
it without this textbook; such pairs are dropped by the filter.

    cd /tmp && /data/stage2b/venv/bin/python -I -B -W ignore step3_qgen.py
Output: /data/stage3/course_qa/candidates_raw.jsonl (append-only, resumable).
"""
from __future__ import annotations

import json
import random
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import s3_common as S  # noqa: E402

OUT = S.ROOT / "course_qa"
RAW = OUT / "candidates_raw.jsonl"
PROVIDER = "deepseek"
N_PASSAGES = 180
MIN_WORDS = 120
SEED = 2026

PROMPT = """You are helping build a test of whether an AI assistant can answer questions about a specific Data Structures course. The course textbook is "Open Data Structures" (Java edition) by Pat Morin. Below is one passage from it.

Write up to 2 questions that a student in this course could ask and whose answer is stated in this passage.

Rules:
- The answer must be stated in the passage (not just implied), short (at most 15 words), and unambiguous.
- Prefer course-specific content: the textbook's own names for structures and methods, its conventions and notation, specific constants or rules it uses, the details of its worked examples, analyses and figures, and statements of its exercises. Avoid general facts that any encyclopedia states (for example "what is the worst-case time of binary search").
- Each question must make sense on its own, without seeing the passage. Do not write "according to the passage". You may write "in our course textbook" or "in the course notes" when needed.
- Do not copy long phrases from the passage into the question.
- For each pair, set "general_knowledge" to true if a well-read computer science student could answer it correctly WITHOUT this textbook, else false.

Return only JSON, no other text:
[{{"question": "...", "answer": "...", "general_knowledge": false}}]

Passage ({title}):
{text}"""


def passages() -> list[dict]:
    return S.read_jsonl(S.COURSE_INDEX / "passages_meta.jsonl")


def pick(ps: list[dict]) -> list[dict]:
    by_sec = defaultdict(list)
    for p in ps:
        if p["n_words"] >= MIN_WORDS:
            by_sec[p["section"]].append(p)
    rng = random.Random(SEED)
    secs = sorted(by_sec)
    for s in secs:
        rng.shuffle(by_sec[s])
    rng.shuffle(secs)
    out = []
    while len(out) < N_PASSAGES and any(by_sec[s] for s in secs):
        for s in secs:
            if by_sec[s] and len(out) < N_PASSAGES:
                out.append(by_sec[s].pop())
    return out


def parse(text: str) -> list[dict]:
    m = re.search(r"\[.*\]", text or "", flags=re.S)
    if not m:
        return []
    try:
        arr = json.loads(m.group(0))
    except json.JSONDecodeError:
        return []
    out = []
    for x in arr if isinstance(arr, list) else []:
        if isinstance(x, dict) and str(x.get("question", "")).strip() and str(x.get("answer", "")).strip():
            out.append({"question": str(x["question"]).strip(), "answer": str(x["answer"]).strip(),
                        "general_knowledge": bool(x.get("general_knowledge", False))})
    return out[:2]


def main() -> None:
    S.load_env()
    OUT.mkdir(parents=True, exist_ok=True)
    chosen = pick(passages())
    (OUT / "draft_passages.json").write_text(json.dumps({"seed": SEED, "n": len(chosen), "min_words": MIN_WORDS,
                                                         "provider": PROVIDER, "model": S.API_MODELS[PROVIDER],
                                                         "passage_ids": [p["id"] for p in chosen]}, indent=1))
    done = {r["passage_id"] for r in S.read_jsonl(RAW) if r.get("ok")}
    fails = defaultdict(int)
    for r in S.read_jsonl(RAW):
        if not r.get("ok"):
            fails[r["passage_id"]] += 1
    for p in chosen:
        if p["id"] in done or fails[p["id"]] >= 3:
            continue
        title, text = p["contents"].split("\n", 1) if "contents" in p else (p["section_title"], "")
        msgs = [{"role": "user", "content": PROMPT.format(title=title, text=text)}]
        try:
            g = S.api_call(PROVIDER, msgs, f"step3_draft:{p['id']}")
        except S.CapReached as e:
            S.cap_event(PROVIDER, f"step3 drafting stopped: {e}")
            break
        except Exception as e:  # noqa: BLE001
            S.C.append_jsonl(RAW, {"passage_id": p["id"], "ok": False, "error": repr(e)[:500], "ts": S.C.now()})
            S.log(f"draft {p['id']} error {e!r}"[:300])
            continue
        qs = parse(g.get("final_text"))
        S.C.append_jsonl(RAW, {"passage_id": p["id"], "section": p["section"], "ok": bool(qs), "ts": S.C.now(),
                               "status": g.get("status"), "cost_usd": g.get("cost_usd"), "pairs": qs,
                               "final_text": g.get("final_text"), "completion_tokens": g.get("completion_tokens")})
        S.log(f"draft {p['id']} pairs={len(qs)} ${g.get('cost_usd'):.4f} total ${S.spent_total():.3f}")


if __name__ == "__main__":
    main()
