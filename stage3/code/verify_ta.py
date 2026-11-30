"""Check every Step 4 debugging item: buggy code must FAIL its tests, fixed code must PASS. Also checks that the
grader accepts the fixed code when wrapped in a markdown answer. Writes /data/stage3/ta/VERIFY_DEBUG.json."""
import json, re, sys, time
sys.path.insert(0, "/home/lab/morgan-research-advisory/stage3/code")
import ta_items_debug as TD
import ta_sandbox as SB

out = []
for i, it in enumerate(TD.D):
    b = SB.run_tests(it, it["buggy"])
    f = SB.run_tests(it, it["fixed"])
    g = SB.grade_fix(it, f"Here is the fix:\n\n```{it['lang']}\n{it['fixed']}\n```\n")
    ok = (not b["passed"]) and f["passed"] and g["passed"]
    out.append({"i": i, "lang": it["lang"], "func": it["func"], "buggy_fails": not b["passed"], "fixed_passes": f["passed"],
                "grader_accepts_fixed": g["passed"], "ok": ok, "fixed_out": "" if f["passed"] else f["out"][-300:]})
    print(i, it["lang"], it["func"], "OK" if ok else f"PROBLEM buggy_pass={b['passed']} fixed={f['passed']} grader={g['passed']} {f['out'][-200:]!r}", flush=True)
res = {"created": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "n": len(out), "n_ok": sum(r["ok"] for r in out), "items": out}
import os; os.makedirs("/data/stage3/ta", exist_ok=True)
json.dump(res, open("/data/stage3/ta/VERIFY_DEBUG.json", "w"), indent=1)
print("n_ok", res["n_ok"], "/", res["n"])
