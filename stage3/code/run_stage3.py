"""Stage 3 unattended GPU runner. Started by watchdog.sh (cron */10) in tmux session "stage3", window "runner".

Steps run in order. Each step function returns True (done), False (stopped early: PAUSE / not finished) or None
(prerequisites not ready yet: skipped for now, later steps may still run if they do not depend on it).
A step that raises is retried on later starts; after 3 failures it is marked failed, logged in DEVIATIONS.md and skipped.
The runner exits when no step can make progress; the watchdog starts it again (new steps added to STEPS are picked up).
    cd /tmp && /data/stage2b/venv/bin/python -I -B -W ignore run_stage3.py
"""
from __future__ import annotations

import fcntl
import importlib
import json
import sys
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import s3_common as S  # noqa: E402

C = S.C
STEPS_DIR = S.ROOT / "steps"
MAX_FAILS = 3


def mark(name: str, kind: str, text: str = "") -> None:
    STEPS_DIR.mkdir(parents=True, exist_ok=True)
    (STEPS_DIR / f"{name}.{kind}").write_text(f"{C.now()} {text}\n")


def state(name: str) -> str | None:
    for k in ("done", "failed", "skipped"):
        if (STEPS_DIR / f"{name}.{k}").exists():
            return k
    return None


def fails(name: str) -> int:
    f = STEPS_DIR / f"{name}.fails"
    return int(f.read_text().split()[0]) if f.exists() else 0


def drafting_done() -> bool:
    import step3_qgen as Q
    info = S.ROOT / "course_qa" / "draft_passages.json"
    if not info.exists():
        return False
    ids = json.loads(info.read_text())["passage_ids"]
    ok, nf = set(), {}
    for r in S.read_jsonl(Q.RAW):
        if r.get("ok"):
            ok.add(r["passage_id"])
        else:
            nf[r["passage_id"]] = nf.get(r["passage_id"], 0) + 1
    capped = any(True for _ in S.read_jsonl(S.ROOT / "cap_events.jsonl"))
    return all(p in ok or nf.get(p, 0) >= 3 for p in ids) or capped


# ----------------------------------------------------------------------------- steps

def s3_support():
    if not drafting_done():
        return None
    import step3_qfilter as F
    F.support()
    return not (S.ROOT / "PAUSE").exists()


def s3_select():
    if state("s3_support") != "done":
        return None
    import step3_qfilter as F
    if not (S.ROOT / "course_qa" / "SELECTION_INFO.json").exists():
        F.select()
    return True


def s3_freeze():
    if state("s3_select") != "done":
        return None
    if not (S.ROOT / "PREREG_STEP3.ready").exists():
        return None   # the Step 3 pre-registration text must be written first
    import step3_run as T
    if not T.CONFIG.exists():
        sha = T.freeze()
        S.note("PROGRESS.md", f"STEP3_CONFIG.json frozen, SHA-256 `{sha}`.")
    S.set_api_tasks()
    return True


def _need(*names):
    return all(state(n) == "done" for n in names)


def s3_prep_dev():
    if not _need("s3_freeze"):
        return None
    import step3_run as T
    return T.step_prep("dev")


def s3_dev_local():
    if not _need("s3_prep_dev"):
        return None
    import step3_run as T
    return T.step_local("dev", order=[(S.ORN, c) for c in T.CONDS])


def s3_prep_test():
    if not _need("s3_freeze"):
        return None
    import step3_run as T
    return T.step_prep("test")


def s3_judge_dev():
    if not _need("s3_dev_local"):
        return None
    import step3_run as T
    return T.step_judge("dev")


def s3_test_ornith():
    if not _need("s3_prep_test"):
        return None
    import step3_run as T
    return T.step_local("test", order=[(S.ORN, c) for c in T.CONDS])


def s3_test_qwen():
    if not _need("s3_prep_test"):
        return None
    import step3_run as T
    return T.step_local("test", order=[(S.QWEN, c) for c in T.CONDS])


def s3_judge_test():
    if not _need("s3_test_ornith", "s3_test_qwen"):
        return None
    import step3_run as T
    return T.step_judge("test")


STEPS = ["s3_support", "s3_select", "s3_freeze", "s3_prep_dev", "s3_prep_test", "s3_dev_local", "s3_judge_dev",
         "s3_test_ornith", "s3_test_qwen", "s3_judge_test"]
EXTRA_MODULES = ["steps_later"]  # later steps (Steps 4-6) are added in steps_later.py: STEPS list + functions


S3_READY = {
    "s3_support": lambda: drafting_done(),
    "s3_select": lambda: _need("s3_support"),
    "s3_freeze": lambda: _need("s3_select") and (S.ROOT / "PREREG_STEP3.ready").exists(),
    "s3_prep_dev": lambda: _need("s3_freeze"),
    "s3_prep_test": lambda: _need("s3_freeze"),
    "s3_dev_local": lambda: _need("s3_prep_dev"),
    "s3_judge_dev": lambda: _need("s3_dev_local"),
    "s3_test_ornith": lambda: _need("s3_prep_test"),
    "s3_test_qwen": lambda: _need("s3_prep_test"),
    "s3_judge_test": lambda: _need("s3_test_ornith", "s3_test_qwen"),
}


def step3_runnable() -> bool:
    """True when some Step 3 step is not finished and its prerequisites are met (later steps then yield the GPU)."""
    return any(state(n) is None and f() for n, f in S3_READY.items())


def all_steps() -> list[tuple[str, object]]:
    out = [(n, globals()[n]) for n in STEPS]
    for m in EXTRA_MODULES:
        try:
            mod = importlib.import_module(m)
        except ModuleNotFoundError:
            continue
        out += [(n, getattr(mod, n)) for n in mod.STEPS]
    return out


def main() -> None:
    lock = open(S.ROOT / ".runner.lock", "a+")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit("another Stage 3 runner holds .runner.lock")
    progress = True
    while progress:
        progress = False
        for name, fn in all_steps():
            if (S.ROOT / "PAUSE").exists():
                S.log("PAUSE present: runner exits")
                return
            if state(name):
                continue
            S.log(f"step {name}: start")
            S.YIELD = None if name in STEPS else step3_runnable  # only later steps give the GPU back to Step 3
            try:
                r = fn()
            except Exception as e:  # noqa: BLE001
                n = fails(name) + 1
                (STEPS_DIR / f"{name}.fails").parent.mkdir(parents=True, exist_ok=True)
                (STEPS_DIR / f"{name}.fails").write_text(f"{n} {C.now()} {e!r}"[:2000] + "\n" + traceback.format_exc()[-4000:])
                S.log(f"step {name}: FAILED ({n}/{MAX_FAILS}): {e!r}")
                if n >= MAX_FAILS:
                    mark(name, "failed", repr(e)[:500])
                    S.note("DEVIATIONS.md", f"Step `{name}` failed {MAX_FAILS} times and was skipped: {repr(e)[:300]} (traceback in steps/{name}.fails)")
                time.sleep(30)
                return  # watchdog restarts the runner
            if r is True:
                mark(name, "done")
                S.note("PROGRESS.md", f"step `{name}` done")
                progress = True
            elif r is None:
                S.log(f"step {name}: waiting for prerequisites")
            elif name not in STEPS and step3_runnable() and not (S.ROOT / "PAUSE").exists():
                S.log(f"step {name}: yielded to Step 3; restarting the step loop")
                progress = True
                break
            else:
                S.log(f"step {name}: stopped early")
                return
    S.log("runner: no step can make progress now; exiting")


if __name__ == "__main__":
    main()
