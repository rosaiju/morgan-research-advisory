"""Stage 3 API runner (no GPU): one thread per provider, conditions in order, resumable, append-only, behind the global
$40 guard (s3_common.api_call). Settings = frozen Stage 2G callers (effort "high", 18,560-token cap, no tools/search).
    cd /tmp && /data/stage2b/venv/bin/python -I -B -W ignore s3_api.py <task> [<task> ...]
Tasks: step3 (course QA test: none, course), step4 (TA test), step6 (extra benchmark items) -- each defined by its step module.
A provider stops for good when the cap guard fires (logged in COSTS.md / DEVIATIONS.md).
"""
from __future__ import annotations

import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import s3_common as S  # noqa: E402

C = S.C
MAX_ITEM_ATTEMPTS = 3
MAX_CONSECUTIVE_ERRORS = 8
_stop = {p: False for p in S.API_MODELS}


def task_jobs(task: str, provider: str):
    """[(out_dir, jobs or None)]; None = not ready yet (waits)."""
    if task == "step3":
        import step3_run as T3
        cj = T3.api_jobs(provider)
        return [(T3.BASE / "test" / "runs" / c, cj[c]) for c in ("none", "course")]
    if task == "step4":
        import step4_run as T4
        return T4.api_jobs(provider)
    if task == "step6":
        import step6_run as T6
        return T6.api_jobs(provider)
    raise ValueError(task)


AUTH_RETRY_S = 6 * 3600


def _auth_flag(provider: str) -> Path:
    return S.ROOT / f"API_AUTH_FAILED_{provider}"


def _is_auth_error(e: Exception) -> bool:
    t = repr(e)
    return "AuthenticationError" in t or "401" in t and ("api-key" in t.lower() or "api key" in t.lower() or "authentication" in t.lower())


def run_provider(provider: str, tasks: list[str]) -> None:
    """Runs the provider's tasks; while its key is rejected, the thread waits and re-probes every AUTH_RETRY_S
    (a long-lived runner must re-probe itself: it is not restarted while other providers still wait for work)."""
    flag = _auth_flag(provider)
    announced = False
    while True:
        if flag.exists() and time.time() - flag.stat().st_mtime < AUTH_RETRY_S:
            if not announced:
                S.log(f"API {provider}: key rejected earlier ({flag.name}); next probe after {AUTH_RETRY_S // 3600} h")
                announced = True
            if _stop[provider] or (S.ROOT / "PAUSE_API").exists():
                return
            time.sleep(60)
            continue
        announced = False
        if _run_provider(provider, tasks) != "auth":
            return


def _run_provider(provider: str, tasks: list[str]):
    model = S.API_MODELS[provider]
    errors = 0
    flag = _auth_flag(provider)
    for task in tasks:
        while True:
            if _stop[provider]:
                return
            pending = False
            for out, jobs in task_jobs(task, provider):
                if jobs is None:
                    pending = True
                    continue
                raw = out / model / "raw.jsonl"
                done = {r["item_id"] for r in C.read_jsonl(raw)}
                fails: dict = {}
                for r in C.read_jsonl(out / model / "attempts_failed.jsonl"):
                    fails[r["item_id"]] = fails.get(r["item_id"], 0) + 1
                for it, msgs in jobs:
                    iid = it["item_id"]
                    if iid in done or fails.get(iid, 0) >= MAX_ITEM_ATTEMPTS:
                        continue
                    if (S.ROOT / "PAUSE_API").exists():
                        S.log("PAUSE_API present: stopping API runner")
                        return
                    try:
                        g = S.api_call(provider, msgs, f"{task}:{out.name}:{iid}")
                    except S.CapReached as e:
                        S.cap_event(provider, f"stopped before {task}/{out.name}/{iid}: {e}")
                        _stop[provider] = True
                        return
                    except Exception as e:  # noqa: BLE001
                        S.log(f"{model} {task}/{out.name} {iid} API error: {e!r}"[:400])
                        if _is_auth_error(e):
                            # the key in .env is rejected: no attempt is counted against the item; pause this provider
                            if not flag.exists():
                                S.note("DEVIATIONS.md", f"API {provider}: the key in /data/stage2b/.env is rejected ({type(e).__name__}, 401). "
                                                        f"{provider} calls are paused and re-probed every {AUTH_RETRY_S // 3600} h; "
                                                        "results for this model are missing until the owner replaces the key.")
                            flag.write_text(f"{C.now()} {e!r}"[:500] + "\n")
                            return "auth"
                        C.append_jsonl(out / model / "attempts_failed.jsonl", {"item_id": iid, "model": model, "timestamp": C.now(), "error": repr(e)[:1000]})
                        fails[iid] = fails.get(iid, 0) + 1
                        errors += 1
                        if errors >= MAX_CONSECUTIVE_ERRORS:
                            S.note("DEVIATIONS.md", f"API {provider}: {MAX_CONSECUTIVE_ERRORS} errors in a row ({e!r}"[:300] + "); provider stopped for this run.")
                            return
                        time.sleep(20)
                        continue
                    errors = 0
                    if flag.exists():
                        flag.unlink()
                        S.note("DECISIONS.md", f"API {provider}: key accepted again at {C.now()}; calls resumed.")
                    rec = {"item_id": iid, "model": model, "provider": provider, "condition": out.name, "benchmark": it["benchmark"],
                           "tier": it.get("tier"), "timestamp": C.now(), "item_sha256": it["item_sha256"], "attempt": fails.get(iid, 0) + 1,
                           "messages_sha256": C.sha256_text(__import__("json").dumps(msgs, ensure_ascii=False)), **g}
                    C.append_jsonl(raw, rec)
                    S.log(f"{model} {task}/{out.name} {iid} {rec['status']} out={rec.get('completion_tokens')} ${rec['cost_usd']:.4f} total ${S.spent_total():.2f}")
            if not pending:
                break
            time.sleep(300)  # a condition waits for its passages
    S.log(f"API {provider}: tasks {tasks} finished")


def main(tasks: list[str]) -> None:
    S.load_env()
    ths = [threading.Thread(target=run_provider, args=(p, tasks), daemon=False) for p in S.API_MODELS]
    for t in ths:
        t.start()
    for t in ths:
        t.join()
    S.write_costs_md()


if __name__ == "__main__":
    main(sys.argv[1:])
