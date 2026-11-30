"""Stage 3 generation core = Stage 2G g_gen with the Stage 3 paths. The frozen request construction (gen.generate /
client.stream_chat, unchanged) and the Stage 2E/2F/2G retry policy. Additions that do not change what the model sees:
- t_start_epoch / t_end_epoch of every request (wall clock) so GPU energy can be attributed per answer (Step 7);
- ttfa_s = time to the first ANSWER token (gen already returns ttft_s = first token of any kind, and wall_s).
Stop file: /data/stage3/PAUSE.
"""
from __future__ import annotations

import json
import sys
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import s3_common as S  # noqa: E402

C, P, gen, R = S.C, S.P, S.gen, S.R

_LAST: dict = {}
if not getattr(C.client, "_s3_patched", False):
    _orig_stream = C.client.stream_chat

    def _stream(port, body, **kw):
        rec = _orig_stream(port, body, **kw)
        _LAST.clear()
        _LAST.update(timings=rec.get("timings"), ttfa_s=rec.get("t_first_final_s"))
        return rec
    C.client.stream_chat = _stream
    C.client._s3_patched = True


def original_seed(item_id: str) -> int:
    return C.item_seed(item_id)


def generate(sm, out: Path, model: str, item: dict, messages: list[dict], seed: int, extra: dict | None = None,
             cfg: dict | None = None) -> dict:
    meta = S.model_meta(model)
    cfg = cfg or S.model_cfg(model)
    rec = None
    for attempt in range(1, R.MAX_ATTEMPTS + 1):
        srv = sm.ensure(model)
        if not sm.healthy():
            srv = sm.restart("health check failed for 5 min before item")
        t0 = time.time()
        _LAST.clear()
        try:
            g = gen.generate(srv, cfg, messages, seed)
        except Exception as e:  # noqa: BLE001
            g = {"error": f"harness_exception: {e!r}"[:500], "abort": None, "finish_reason": None,
                 "traceback": traceback.format_exc()[-2000:], "reasoning_text": "", "final_text": "",
                 "wall_s": round(time.time() - t0, 3)}
        t1 = time.time()
        tm = _LAST.get("timings") or {}
        st = gen.raw_status(g)
        rec = {"item_id": item["item_id"], "model": model, "benchmark": item["benchmark"], "tier": item.get("tier"),
               "status": st, "attempt": attempt, "timestamp": C.now(), "seconds": g.get("wall_s"),
               "t_start_epoch": round(t0, 3), "t_end_epoch": round(t1, 3),
               "thinking_length_tokens": g.get("reasoning_tokens"), "thinking_length_chars": len(g.get("reasoning_text") or ""),
               "forced_conclusion": C.BUDGET_MESSAGE.strip()[:30] in (g.get("reasoning_text") or ""),
               "item_sha256": item["item_sha256"], "llama_build": meta["llama_build"], "quant": meta["quant"],
               "messages_sha256": C.sha256_text(json.dumps(messages, ensure_ascii=False)),
               "predicted_n": tm.get("predicted_n"), "predicted_ms": tm.get("predicted_ms"),
               "ttfa_s": _LAST.get("ttfa_s"), **(extra or {}), **g}
        if st != "INFRA_ERROR":
            return rec
        C.append_jsonl(out / model / "attempts_failed.jsonl", rec)
        S.log(f"{model} {item['item_id']} attempt {attempt} infra error: {g.get('error') or g.get('abort')}")
        sm.restart(f"no response / error on {item['item_id']}: {g.get('error') or g.get('abort')}")
    rec["status"] = "INFRASTRUCTURE_FAILURE"
    return rec


def run_jobs(out: Path, model: str, jobs: list[tuple[dict, list[dict]]], *, label: str, seed_fn=original_seed,
             extra=None, cfg: dict | None = None) -> bool:
    """(item, messages) jobs for one model into <out>/<model>/raw.jsonl (append-only, resumable). True if complete."""
    (out / model).mkdir(parents=True, exist_ok=True)
    done = {r["item_id"] for r in C.read_jsonl(out / model / "raw.jsonl") if r.get("item_id")}
    todo = [(i, m) for i, m in jobs if i["item_id"] not in done]
    S.log(f"{label} {model}: {len(todo)} of {len(jobs)} to run")
    if not todo:
        return True
    with P.gpu_lock(f"stage3 {label} {model}"):
        sm = R.ServerManager(out)
        try:
            for item, msgs in todo:
                if (S.ROOT / "PAUSE").exists():
                    S.log("PAUSE file present: stopping")
                    return False
                if S.should_yield():
                    S.log(f"{label} {model}: yielding the GPU to a Step 3 step")
                    return False
                while R.free_gb(out) < R.MIN_FREE_GB:
                    S.log(f"PAUSED: /data free {R.free_gb(out):.1f} GB < {R.MIN_FREE_GB} GB")
                    sm.stop()
                    time.sleep(600)
                ex = dict(extra(item) if extra else {})
                rec = generate(sm, out, model, item, msgs, seed_fn(item["item_id"]), ex, cfg)
                C.append_jsonl(out / model / "raw.jsonl", rec)
                S.log(f"{label} {model} {item['item_id']} status={rec['status']} prompt={rec.get('prompt_tokens')} "
                      f"tokens={rec.get('completion_tokens')} think={rec.get('thinking_length_tokens')} "
                      f"forced={rec['forced_conclusion']} {rec.get('seconds')}s")
        finally:
            sm.stop()
    return True


def short_call(sm, model: str, messages: list[dict], seed: int, max_tokens: int, cfg: dict) -> dict:
    """A short auxiliary call (rewrite / router / support check) on the running server, frozen aux settings."""
    body = gen.body_for(cfg, messages, seed, max_tokens=max_tokens)
    t0 = time.time()
    rec = C.client.stream_chat(C.PORT, body, first_token_s=C.NO_RESPONSE_S, stall_s=C.NO_RESPONSE_S, total_s=1800, loop_stop=False)
    return {"final_text": rec["final_text"], "reasoning_text": rec["reasoning_text"], "error": rec["error"], "abort": rec["abort"],
            "finish_reason": rec["finish_reason"], "seconds": round(time.time() - t0, 3), "t_start_epoch": round(t0, 3),
            "t_end_epoch": round(time.time(), 3), "usage": rec.get("usage")}
