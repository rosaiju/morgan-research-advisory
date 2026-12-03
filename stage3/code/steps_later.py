"""Runner steps for Stage 3 Steps 4-6 (imported by run_stage3.py after its Step 3 steps).
Same contract: True = done, False = stopped early (PAUSE or yielded the GPU to Step 3), None = prerequisites not ready."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import s3_common as S  # noqa: E402
import run_stage3 as RS  # noqa: E402

C = S.C


def _need(*names):
    return all(RS.state(n) == "done" for n in names)


# ----------------------------------------------------------------------------- Step 4

def s4_prep_dev():
    if not (S.ROOT / "ta" / "VERIFY_DEBUG.json").exists():
        return None
    import step4_run as T
    return T.step_prep("dev")


def s4_dev_ornith():
    if not _need("s4_prep_dev"):
        return None
    import step4_run as T
    import s3_gen
    return s3_gen.run_jobs(T.BASE / "dev" / "runs" / "none", S.ORN, T.jobs("dev", S.ORN, "none"), label="step4 dev none",
                           extra=T.extra_fn("dev", S.ORN, "none"))


def s4_judge_dev():
    if not _need("s4_dev_ornith"):
        return None
    import step4_run as T
    return T.step_judge("dev", conds=["none"])


def s4_freeze():
    if not _need("s4_judge_dev") or not (S.ROOT / "PREREG_STEP4.ready").exists():
        return None
    import step4_run as T
    import s3_rubric as RB
    if T.CONFIG.exists():
        return True
    lab = RB.labels(T.BASE / "dev" / "runs" / "none")
    prim = [v for (j, m, i), v in lab.items() if j == RB.PRIMARY]
    rate = sum(v["parsed"] for v in prim) / max(1, len(prim))
    S.note("PROGRESS.md", f"Step 4 dev: primary rubric judge parse rate {sum(v['parsed'] for v in prim)}/{len(prim)} "
                          f"(/data/stage3/step4/dev/runs/none/judge/rubric_gpt-oss-20b_raw.jsonl)")
    if rate < 0.9:
        marker = S.ROOT / "steps" / "s4_freeze.blocked"
        if not marker.exists():
            marker.write_text(f"{C.now()} primary parse rate {rate:.3f} < 0.9 on dev: rubric prompt needs a dev fix before freeze\n")
            S.note("DECISIONS.md", f"Step 4 freeze held: primary judge parse rate on dev {rate:.3f} < 0.90 (pre-registered rule); fix on dev first.")
        return None
    sha = T.freeze()
    S.note("PROGRESS.md", f"STEP4_CONFIG.json frozen, SHA-256 `{sha}`.")
    return True


def s4_prep_test():
    if not _need("s4_freeze"):
        return None
    import step4_run as T
    return T.step_prep("test")


def s4_test_main():
    if not _need("s4_prep_test"):
        return None
    import step4_run as T
    return T.step_local("test", order=[(S.ORN, "none"), (S.ORN, "wiki"), (S.QWEN, "none"), (S.QWEN, "wiki")])


def s4_judge_test_main():
    if not _need("s4_test_main"):
        return None
    import step4_run as T
    return T.step_judge("test", conds=["none", "wiki"])


def s4_test_course():
    if not _need("s4_judge_test_main"):
        return None
    import step4_run as T
    return T.step_local("test", order=[(S.ORN, "course"), (S.QWEN, "course")])


def s4_judge_test_course():
    if not _need("s4_test_course"):
        return None
    import step4_run as T
    return T.step_judge("test", conds=["course"])


def s4_judge_api():
    """Rubric-judge the closed models' TA answers once the API task has finished them (re-runs pick up new answers)."""
    if not _need("s4_judge_test_main"):
        return None
    import step4_run as T
    out = T.BASE / "test" / "runs" / "none"
    ta = T.ta_rows("test")
    ans = T.answers(out, set(ta))
    def finished(p, m):
        done = {r["item_id"] for r in ans.get(m, [])}
        nf: dict = {}
        for r in S.read_jsonl(out / m / "attempts_failed.jsonl"):
            nf[r["item_id"]] = nf.get(r["item_id"], 0) + 1
        # a provider whose key is rejected (API_AUTH_FAILED_<p>) is not waited for; if its key is fixed later, its answers
        # are judged by re-running T.step_judge (it skips answers that already have verdicts)
        return _api_stopped(p) or (S.ROOT / f"API_AUTH_FAILED_{p}").exists() or all(i in done or nf.get(i, 0) >= 3 for i in ta)
    complete = all(finished(p, m) for p, m in S.API_MODELS.items())
    if not complete:
        return None
    return T.step_judge("test", conds=["none"])


def _api_stopped(provider: str) -> bool:
    """Provider stopped for good (cap reached) or all its items exhausted their attempts."""
    return any(r.get("provider") == provider for r in S.read_jsonl(S.ROOT / "cap_events.jsonl"))


# ----------------------------------------------------------------------------- Step 5

def s5_build():
    if not (_need("s3_select") and (S.ROOT / "ta" / "BUILD_INFO.json").exists() and (S.ROOT / "PREREG_STEP5.ready").exists()):
        return None
    import step5_run as F
    info = F.build()
    S.note("PROGRESS.md", f"Step 5 sets built: test {info['test']['labels']}, dev {info['dev']['labels']} (/data/stage3/step5/BUILD_INFO.json)")
    return True


def s5_tune_dev():
    if not _need("s5_build"):
        return None
    import step5_run as F
    if F.CONFIG.exists():
        return True
    best = F.tune()
    S.note("DECISIONS.md", f"Step 5 router chosen on dev: `{best['instruction']}` + `{best['rule']}`, balanced accuracy {100 * best['balanced_mean']:.1f}% "
                           f"averaged over both local models (/data/stage3/step5/TUNING_DEV.json).")
    return True


def s5_freeze():
    if not _need("s5_tune_dev"):
        return None
    import step5_run as F
    if not F.CONFIG.exists():
        best = __import__("json").loads((F.BASE / "TUNING_DEV.json").read_text())["best"]
        sha = F.freeze(best)
        S.note("PROGRESS.md", f"ROUTER3_CONFIG.json frozen, SHA-256 `{sha}`.")
    return True


def s5_sq_prep():
    if not _need("s5_freeze"):
        return None
    import step5_run as F
    return F.sq_prep()


def s5_route_test():
    if not _need("s5_freeze"):
        return None
    import step5_run as F
    return F.route_test()


def s5_sq_local():
    if not _need("s5_sq_prep"):
        return None
    import step5_run as F
    return F.sq_local()


def s5_sq_judge():
    if not _need("s5_sq_local"):
        return None
    import step5_run as F
    return F.sq_judge()


def s5_report():
    if not _need("s5_sq_judge", "s5_route_test", "s3_judge_test", "s4_judge_test_main", "s4_judge_test_course"):
        return None
    import step5_run as F
    F.report()
    return True


# ----------------------------------------------------------------------------- Step 6 (optional)

def s6_build():
    if not (S.ROOT / "PREREG_STEP6.ready").exists():
        return None
    import step6_run as T6
    if not (T6.BASE / "items_test.jsonl").exists():
        import step6_build as B6
        B6.main()
    if not T6.CONFIG.exists():
        sha = T6.freeze()
        S.note("PROGRESS.md", f"STEP6_CONFIG.json frozen, SHA-256 `{sha}`.")
    return True


def _s6_local(model, seed):
    if not _need("s6_build", "s5_sq_judge", "s4_judge_test_course"):
        return None  # Step 6 GPU work only after Steps 3-5 have their answers
    import step6_run as T6
    return T6.step_local(model, seed)


def s6_ornith_s1():
    return _s6_local(S.ORN, 1)


def s6_qwen_s1():
    return _s6_local(S.QWEN, 1) if _need("s6_ornith_s1") else None


def s6_judge_s1():
    if not _need("s6_qwen_s1"):
        return None
    import step6_run as T6
    return T6.step_judge()


def s6_qwen_s2():
    return _s6_local(S.QWEN, 2) if _need("s6_judge_s1") else None


def s6_qwen_s3():
    return _s6_local(S.QWEN, 3) if _need("s6_qwen_s2") else None


def s6_judge_all():
    if not _need("s6_qwen_s3"):
        return None
    import step6_run as T6
    return T6.step_judge()


STEPS = ["s4_prep_dev", "s4_dev_ornith", "s4_judge_dev", "s4_freeze", "s4_prep_test", "s4_test_main", "s4_judge_test_main",
         "s4_test_course", "s4_judge_test_course", "s4_judge_api",
         "s5_build", "s5_tune_dev", "s5_freeze", "s5_sq_prep", "s5_route_test", "s5_sq_local", "s5_sq_judge", "s5_report",
         "s6_build", "s6_ornith_s1", "s6_qwen_s1", "s6_judge_s1", "s6_qwen_s2", "s6_qwen_s3", "s6_judge_all"]
