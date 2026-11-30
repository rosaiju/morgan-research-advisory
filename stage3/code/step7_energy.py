"""Stage 3 Step 7: energy per local answer and cost comparison.

Measured: GPU 1 (RTX 4500 Ada, runs every local LLM) power.draw from nvidia-smi, one sample per second
(energy/logs/gpu_power_*.csv, UTC timestamps). Energy of one answer = trapezoid integral of GPU-1 power over
[t_start_epoch, t_end_epoch] of that answer (generation only; the answer's raw.jsonl record). Also reported: the same
integral minus GPU-1 idle power (median power.draw of samples with 0% utilization and no model loaded, i.e. memory.used
< 1 GB), to separate the marginal cost from the always-on baseline.
NOT measured: the two Quadro T1000 cards (nvidia-smi reports power N/A; they run the search embedder/reranker),
CPU, RAM, disks, PSU losses. A clearly-labelled upper-bound line adds the T1000s at their 50 W power limit for the time
retrieval took (retrieval_seconds), as an assumption.
Assumptions (stated, not measured): electricity $0.15/kWh (brief); hardware prices in HARDWARE_ASSUMPTIONS.
API cost per answer: the measured cost_usd of the closed models' answers on the same item sets (api_ledger / raw.jsonl).
    cd /tmp && /data/stage2b/venv/bin/python -I -B -W ignore step7_energy.py
"""
from __future__ import annotations

import bisect
import csv
import glob
import json
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import s3_common as S  # noqa: E402

C = S.C
LOGS = S.ROOT / "energy" / "logs"
PRICE_KWH = 0.15
LLM_GPU = 1
T1000_LIMIT_W = 50.0  # nvidia-smi power.limit of GPUs 0 and 2 (queried 2026-11-30)
HARDWARE_ASSUMPTIONS = {
    # ASSUMPTIONS, not measurements: rough purchase prices used only for the break-even illustration.
    "gpu_only_rtx4500ada_usd": 2500.0,
    "whole_workstation_usd": 6000.0,
}
RUN_GLOBS = {
    "step3 course QA": "step3/test/runs/*/{m}/raw.jsonl",
    "step4 TA": "step4/test/runs/*/{m}/raw.jsonl",
    "step5 fresh SimpleQA": "step5/sq_test/runs/*/{m}/raw.jsonl",
    "step6": "step6/runs/*/{m}/raw.jsonl",
}


def load_power():
    ts, pw, idle = [], [], []
    for f in sorted(glob.glob(str(LOGS / "gpu_power_*.csv"))):
        with open(f) as fh:
            for row in csv.reader(fh):
                if len(row) < 6 or row[1].strip() != str(LLM_GPU):
                    continue
                try:
                    t = datetime.strptime(row[0].strip(), "%Y/%m/%d %H:%M:%S.%f").replace(tzinfo=timezone.utc).timestamp()
                    p = float(row[2])
                except ValueError:
                    continue
                ts.append(t)
                pw.append(p)
                if row[3].strip() == "0" and float(row[4]) < 1024:
                    idle.append(p)
    order = sorted(range(len(ts)), key=ts.__getitem__)
    return [ts[i] for i in order], [pw[i] for i in order], (statistics.median(idle) if idle else None), len(idle)


def integrate(ts, pw, a, b):
    """Joules between a and b (trapezoid on 1-s samples; None if the window is not covered by samples)."""
    i, j = bisect.bisect_left(ts, a), bisect.bisect_right(ts, b)
    if i == 0 or j >= len(ts) or j - i < 1:
        return None
    pts = [(a, pw[i - 1] + (pw[i] - pw[i - 1]) * (a - ts[i - 1]) / max(1e-9, ts[i] - ts[i - 1]))]
    pts += [(ts[k], pw[k]) for k in range(i, j)]
    pts.append((b, pw[j - 1] + (pw[j] - pw[j - 1]) * (b - ts[j - 1]) / max(1e-9, ts[j] - ts[j - 1])))
    if max(pts[k + 1][0] - pts[k][0] for k in range(len(pts) - 1)) > 5:
        return None  # gap in the log
    return sum((pts[k + 1][0] - pts[k][0]) * (pts[k + 1][1] + pts[k][1]) / 2 for k in range(len(pts) - 1))


def main() -> dict:
    ts, pw, idle_w, n_idle = load_power()
    res = {"power_samples": len(ts), "idle_w_median": idle_w, "idle_samples": n_idle, "price_kwh": PRICE_KWH,
           "hardware_assumptions": HARDWARE_ASSUMPTIONS, "local": {}, "api": {}, "files": sorted(glob.glob(str(LOGS / "gpu_power_*.csv")))}
    md = ["# Stage 3 Step 7 — energy and cost per answer\n",
          f"Measured: GPU 1 (RTX 4500 Ada) power.draw, 1 sample/s ({len(ts)} samples in `energy/logs/`). "
          f"Idle power of GPU 1 (0% util, no model loaded): median {idle_w if idle_w is None else f'{idle_w:.1f}'} W over {n_idle} samples.",
          "Not measured: the two T1000 cards (power N/A), CPU, RAM, disks, PSU losses — so these are GPU-only lower bounds.",
          f"**Assumption:** electricity ${PRICE_KWH}/kWh (from the brief). Hardware prices below are assumptions for illustration only.\n",
          "## Local models (generation only, per answer)\n",
          "| Model | item set | n answers with full power coverage | median Wh | mean Wh | mean Wh above idle | mean s | electricity $ per 1,000 answers | + T1000 upper bound (assumption: 50 W × retrieval time) |",
          "|---|---|---|---|---|---|---|---|---|"]
    for m in S.LOCAL_MODELS:
        for setname, g in RUN_GLOBS.items():
            wh, wh_net, secs, t1000 = [], [], [], []
            for f in glob.glob(str(S.ROOT / g.format(m=m))):
                for r in C.read_jsonl(Path(f)):
                    a, b = r.get("t_start_epoch"), r.get("t_end_epoch")
                    if not a or not b or r.get("status") not in (None, "OK"):
                        continue
                    j = integrate(ts, pw, a, b)
                    if j is None:
                        continue
                    wh.append(j / 3600)
                    if idle_w is not None:
                        wh_net.append(max(0.0, j - idle_w * (b - a)) / 3600)
                    secs.append(b - a)
                    t1000.append(2 * T1000_LIMIT_W * (r.get("retrieval_seconds") or 0) / 3600)
            if not wh:
                continue
            mean_wh = statistics.mean(wh)
            row = {"n": len(wh), "median_wh": statistics.median(wh), "mean_wh": mean_wh, "mean_wh_above_idle": statistics.mean(wh_net) if wh_net else None,
                   "mean_s": statistics.mean(secs), "usd_per_1000": mean_wh * 1000 / 1000 * PRICE_KWH,
                   "usd_per_1000_with_t1000_upper": (mean_wh + statistics.mean(t1000)) * PRICE_KWH}
            res["local"].setdefault(m, {})[setname] = row
            md.append(f"| {m} | {setname} | {row['n']} | {row['median_wh']:.3f} | {row['mean_wh']:.3f} | "
                      f"{'–' if row['mean_wh_above_idle'] is None else f'{row['mean_wh_above_idle']:.3f}'} | {row['mean_s']:.1f} | "
                      f"{row['usd_per_1000']:.4f} | {row['usd_per_1000_with_t1000_upper']:.4f} |")
    md += ["", "## Closed models (measured API cost of the Stage 3 answers)\n", "| Model | item set | n | mean $ per answer | $ per 1,000 answers |", "|---|---|---|---|---|"]
    for prov, m in S.API_MODELS.items():
        for setname, g in RUN_GLOBS.items():
            costs = [r["cost_usd"] for f in glob.glob(str(S.ROOT / g.format(m=m))) for r in C.read_jsonl(Path(f)) if r.get("cost_usd") is not None]
            if costs:
                row = {"n": len(costs), "mean_usd": statistics.mean(costs), "usd_per_1000": 1000 * statistics.mean(costs)}
                res["api"].setdefault(m, {})[setname] = row
                md.append(f"| {m} | {setname} | {row['n']} | {row['mean_usd']:.5f} | {row['usd_per_1000']:.2f} |")
    md += ["", "## Break-even (illustration; hardware prices are ASSUMPTIONS)\n",
           f"Assumed prices: GPU only ${HARDWARE_ASSUMPTIONS['gpu_only_rtx4500ada_usd']:,.0f}; whole workstation ${HARDWARE_ASSUMPTIONS['whole_workstation_usd']:,.0f}. "
           "Break-even answers = hardware price / (API $ per answer − local electricity $ per answer), same item set; "
           "ignores staff time, depreciation, resale and idle power between jobs.\n",
           "| Local | Closed | item set | API $/answer | local $/answer | answers to break even (GPU only) | (workstation) |", "|---|---|---|---|---|---|---|"]
    res["break_even"] = []
    for m, sets in res["local"].items():
        for setname, lr in sets.items():
            for cm, asets in res["api"].items():
                ar = asets.get(setname)
                if not ar:
                    continue
                local_pa = lr["usd_per_1000"] / 1000
                d = ar["mean_usd"] - local_pa
                be = {k: (v / d if d > 0 else None) for k, v in HARDWARE_ASSUMPTIONS.items()}
                res["break_even"].append({"local": m, "closed": cm, "set": setname, "api_per_answer": ar["mean_usd"], "local_per_answer": local_pa, **be})
                fmt = lambda x: "never (API cheaper)" if x is None else f"{x:,.0f}"  # noqa: E731
                md.append(f"| {m} | {cm} | {setname} | {ar['mean_usd']:.5f} | {local_pa:.6f} | {fmt(be['gpu_only_rtx4500ada_usd'])} | {fmt(be['whole_workstation_usd'])} |")
    md.append("")
    (S.ROOT / "reports").mkdir(exist_ok=True)
    (S.ROOT / "reports" / "STEP7_ENERGY.md").write_text("\n".join(md))
    (S.ROOT / "reports" / "STEP7_ENERGY.json").write_text(json.dumps(res, indent=1))
    (S.ROOT / "figure_data").mkdir(exist_ok=True)
    with (S.ROOT / "figure_data" / "step7_energy_cost.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["kind", "model", "item_set", "n", "usd_per_1000_answers", "mean_wh"])
        for m, sets in res["local"].items():
            for s, r in sets.items():
                w.writerow(["local", m, s, r["n"], r["usd_per_1000"], r["mean_wh"]])
        for m, sets in res["api"].items():
            for s, r in sets.items():
                w.writerow(["api", m, s, r["n"], r["usd_per_1000"], ""])
    print("\n".join(md))
    return res


if __name__ == "__main__":
    main()
