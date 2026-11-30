"""Stage 3 search preparation for any item set (Steps 3-5): auxiliary calls, retrieval on both corpora, gate + fitting.

Aux calls (answering model itself, frozen server; thinking off, greedy, Stage 2E settings; recorded per item):
  - rewrite_wiki  : the frozen Stage 2E rewrite instruction (unchanged), seed rule 'rewrite|<id>' (as 2E/2G);
  - rewrite_course: the same instruction with "Wikipedia passages" -> "course-material passages" (the only change),
                    seed rule 'rewrite-course|<id>';
  - class         : the frozen Stage 2F router call (P(LOOKUP), first-token logprobs), seed rule 'class|<id>' (as 2G);
  - route3        : the Stage 3 three-way router call (Step 5), only when a frozen ROUTER3 instruction is passed.
Retrieval: s3_retrieve.py (frozen Stage 2E search; wiki = Stage 2E indexes, course = Stage 3 course indexes).
Fitting: frozen gate top@0.3 and fit_e.select (3,500-token budget, prompt room 4,992), with the corpus' header:
  wiki   -> the frozen Stage 2D/2E header (unchanged);
  course -> "Here are passages from the course materials that may help. Use them if relevant." (only the source word changes).
"""
from __future__ import annotations

import json
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import s3_common as S  # noqa: E402
import router as RO  # noqa: E402  (Stage 2F, pure functions)

C, P, gen, L, R, PE = S.C, S.P, S.gen, S.L, S.R, S.PE
HEADERS = {"wiki": PE.HEADER, "course": "Here are passages from the course materials that may help. Use them if relevant."}
REWRITE_COURSE = L.REWRITE_INSTRUCTION.replace("the Wikipedia passages", "the course-material passages")
assert REWRITE_COURSE != L.REWRITE_INSTRUCTION
QKEY = {"wiki": "queries_wiki", "course": "queries_course"}


def class_call(srv, messages: list[dict], seed: int, max_tokens: int = L.CHECK_MAX_TOKENS) -> dict:
    """The Stage 2F router call (as Stage 2G b_phase.class_call): thinking off, greedy, 4 tokens, top-20 logprobs."""
    body = gen.body_for({"sampling": L.AUX_SAMPLING, "chat_template_kwargs": L.AUX_KWARGS}, messages, seed, max_tokens=max_tokens)
    body["stream"] = False
    body.pop("stream_options", None)
    body.update(logprobs=True, top_logprobs=20)
    t0 = time.time()
    o = srv.post("/v1/chat/completions", body, timeout=300)
    ch = o["choices"][0]
    top = None
    if (ch.get("logprobs") or {}).get("content"):
        top = ch["logprobs"]["content"][0].get("top_logprobs")
    return {"text": ch["message"].get("content") or "", "top": top, "seconds": round(time.time() - t0, 3),
            "t_start_epoch": round(t0, 3), "finish_reason": ch.get("finish_reason")}


def run_aux(base: Path, model: str, its: list[dict], route3: dict | None = None, tag: str = "aux") -> Path:
    """All aux calls for one model; resumable. route3 = frozen 3-way router spec {"instruction", "labels"} or None."""
    dest = base / tag / f"{model}.jsonl"
    dest.parent.mkdir(parents=True, exist_ok=True)
    done = {r["item_id"] for r in C.read_jsonl(dest) if r.get("ok")}
    todo = [i for i in its if i["item_id"] not in done]
    S.log(f"{tag} {model}: {len(todo)} items")
    if not todo:
        return dest
    bp = S.RT2D.benchmark_boilerplate()
    with P.gpu_lock(f"stage3 {tag} {model}"):
        sm = R.ServerManager(base / tag)
        try:
            for it in todo:
                if (S.ROOT / "PAUSE").exists():
                    return dest
                q = S.RT2D.query_text(it, bp)
                iid = it["item_id"]
                rec = {"item_id": iid, "benchmark": it["benchmark"], "model": model, "timestamp": C.now(), "question_sha256": C.sha256_text(q)}
                ok = True
                for key, instr, seedtag in (("rewrite_wiki", L.REWRITE_INSTRUCTION, "rewrite"), ("rewrite_course", REWRITE_COURSE, "rewrite-course")):
                    g = None
                    for attempt in range(1, R.MAX_ATTEMPTS + 1):
                        sm.ensure(model)
                        if not sm.healthy():
                            sm.restart("health check failed")
                        g = L.aux_call(C, gen, C.PORT, [{"role": "user", "content": instr.format(question=q)}],
                                       L.REWRITE_MAX_TOKENS, C.item_seed(f"{seedtag}|{iid}"))
                        if not g["error"] and g["abort"] not in ("first_token_timeout", "stall_timeout"):
                            break
                        sm.restart(f"aux infra error {g['error'] or g['abort']}")
                    rec[key] = g
                    rec[QKEY["wiki" if key == "rewrite_wiki" else "course"]] = L.parse_queries(g["final_text"])
                    ok = ok and not g["error"]
                calls = [("class", RO.CLASSIFY_INSTRUCTION, f"class|{iid}")]
                if route3:
                    calls.append(("route3", route3["instruction"], f"route3|{iid}"))
                for key, instr, seedtag in calls:
                    for attempt in range(1, R.MAX_ATTEMPTS + 1):
                        srv = sm.ensure(model)
                        try:
                            rec[key] = class_call(srv, [{"role": "user", "content": instr.format(question=q)}], C.item_seed(seedtag),
                                                  max_tokens=route3.get("max_tokens", 4) if key == "route3" else L.CHECK_MAX_TOKENS)
                            break
                        except Exception as e:  # noqa: BLE001
                            if attempt == R.MAX_ATTEMPTS:
                                raise
                            sm.restart(f"{key} call error {e!r}"[:200])
                rec["class_p"] = RO.signal(rec["class"]["top"], rec["class"]["text"], "lookup", "reason")
                rec["ok"] = ok
                C.append_jsonl(dest, rec)
                S.log(f"{tag} {model} {iid} qw={len(rec['queries_wiki'])} qc={len(rec['queries_course'])} class_p={rec['class_p']:.3f}")
        finally:
            sm.stop()
    return dest


def run_retrieve(base: Path, model: str, corpus: str, items_file: Path, tag: str = "aux") -> Path:
    out = base / "retrieval" / f"cands_{corpus}_{model}.jsonl"
    lg = S.ROOT / "logs" / f"retrieve_{base.name}_{corpus}_{model}.log"
    lg.parent.mkdir(exist_ok=True)
    env = {k: v for k, v in os.environ.items() if k not in ("CUDA_VISIBLE_DEVICES",)}
    with lg.open("a") as lf:
        p = subprocess.run([S.E_PY, "-I", "-B", "-W", "ignore", str(S.HERE / "s3_retrieve.py"), "--corpus", corpus, "--model", model,
                            "--items", str(items_file), "--aux", str(base / tag / f"{model}.jsonl"), "--queries-key", QKEY[corpus],
                            "--out", str(out)], stdout=lf, stderr=subprocess.STDOUT, env=env, cwd="/tmp")
    if p.returncode != 0:
        raise RuntimeError(f"s3_retrieve {corpus} {model} exited {p.returncode}; see {lg}")
    return out


def run_fit(base: Path, model: str, corpus: str, its: list[dict], tag: str = "aux") -> Path:
    """Gate (frozen top@0.3) + passage fitting, exactly the Stage 2E/2G rule, with the corpus header."""
    rc = json.loads((S.E2 / "RETRIEVAL_CONFIG.json").read_text())
    assert C.sha256_file(S.E2 / "RETRIEVAL_CONFIG.json") == (S.E2 / "RETRIEVAL_CONFIG.json.sha256").read_text().split()[0]
    sha = C.sha256_file(S.E2 / "RETRIEVAL_CONFIG.json")
    dest = base / "retrieval" / f"retrieval_{corpus}_{model}.jsonl"
    if dest.exists():
        return dest
    cands = S.by_id(base / "retrieval" / f"cands_{corpus}_{model}.jsonl")
    aux = S.by_id(base / tag / f"{model}.jsonl")
    assert all(i["item_id"] in cands for i in its), "missing candidates"
    room = S.prompt_room(model)
    rows = []
    with S.TokServers([model]) as T:
        for it in its:
            c, a = cands[it["item_id"]], aux[it["item_id"]]
            assert c["config_sha256"] == sha
            use = S.gate_e.use_search(rc["selective"], None, c["cands"])
            if use:
                sel = S.fit_e.select(T, model, it["messages"], c["cands"], rc["budget_tokens"], room, keep=rc["retrieval"]["keep"],
                                     min_score=rc.get("min_score"), header=HEADERS[corpus])
            else:
                n0 = T.count(model, it["messages"])
                sel = {"passages": [], "base_tokens": n0, "prompt_tokens": n0, "block_tokens": 0}
            assert sel["prompt_tokens"] <= room, it["item_id"]
            rows.append({"item_id": it["item_id"], "benchmark": it["benchmark"], "model": model, "corpus": corpus, "config_sha256": sha,
                         "queries": c["queries"], "top_rerank": S.gate_e.top_score(c["cands"]), "gate_open": use,
                         "search_used": bool(sel["passages"]), "passage_ids": [p["docid"] for p in sel["passages"]],
                         "cand_ids": [p["docid"] for p in c["cands"]], "passages": sel["passages"],
                         "base_tokens": sel["base_tokens"], "prompt_tokens": sel["prompt_tokens"], "block_tokens": sel["block_tokens"],
                         "timing": c["timing"], "aux_seconds": (a[f"rewrite_{corpus}"].get("seconds") or 0),
                         "class_p": a["class_p"], "class_seconds": a["class"]["seconds"]})
    S.write_jsonl(dest, rows, readonly=True)
    info_p = base / "retrieval" / "RETRIEVAL_INFO.json"
    info = json.loads(info_p.read_text()) if info_p.exists() else {}
    info[f"{corpus}_{model}"] = {"file": str(dest), "sha256": C.sha256_file(dest), "config_sha256": sha, "created": C.now(), "n": len(rows),
                                 "search_used": sum(r["search_used"] for r in rows),
                                 "mean_passages": round(statistics.mean(len(r["passages"]) for r in rows), 2),
                                 "mean_block_tokens": round(statistics.mean(r["block_tokens"] for r in rows)),
                                 "max_prompt_tokens": max(r["prompt_tokens"] for r in rows), "room": room}
    info_p.write_text(json.dumps(info, indent=1))
    S.log(f"retrieval {base.name} {corpus} {model}: {info[f'{corpus}_{model}']}")
    return dest


def retrieval(base: Path, model: str, corpus: str) -> dict[str, dict]:
    p = base / "retrieval" / f"retrieval_{corpus}_{model}.jsonl"
    info = json.loads((base / "retrieval" / "RETRIEVAL_INFO.json").read_text())
    if C.sha256_file(p) != info[f"{corpus}_{model}"]["sha256"]:
        raise SystemExit(f"REFUSED: {p.name} changed after it was recorded")
    return S.by_id(p)


def messages_for(base: Path, model: str, corpus: str | None, item: dict, ret: dict | None = None) -> list[dict]:
    if corpus is None:
        return item["messages"]
    r = (ret or retrieval(base, model, corpus))[item["item_id"]]
    return PE.augment_messages(item["messages"], r["passages"], HEADERS[corpus])


def prep(base: Path, its: list[dict], items_file: Path, models=None, corpora=("wiki", "course"), route3=None, tag="aux") -> None:
    for m in models or S.LOCAL_MODELS:
        run_aux(base, m, its, route3=route3, tag=tag)
    for m in models or S.LOCAL_MODELS:
        for corpus in corpora:
            run_retrieve(base, m, corpus, items_file, tag=tag)
            run_fit(base, m, corpus, its, tag=tag)
