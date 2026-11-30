"""Stage 3 Step 8: figure data. The headline figure = the closed-minus-local gap, step by step.

Rows 1-4 (panel, 230 items excl. CRUXEval): no search -> Stage 2D -> Stage 2E -> Stage 2F, from /data/stage2f/REPORT_DATA.json
("gap" records; CI only exists for the final step there). Then the Stage 3 rows, each on ITS OWN item set (so the x-axis is
"step", not "same questions"): course questions (Step 3: no search; local course search; both sides with course passages),
TA questions (Step 4: closed no-search vs local router setup), and the mixed set (Step 5: local three-way router; the
closed models answered the same items only where they exist in Steps 3/4, so this row is omitted if they do not cover it).
Every row carries its source file.
    cd /tmp && /data/stage2b/venv/bin/python -I -B -W ignore step8_figures.py
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import s3_common as S  # noqa: E402

F2 = Path("/data/stage2f/REPORT_DATA.json")
CLOSED_NAMES = {"Claude Opus 5.5": "claude-opus-5-5", "Gemini 4 Argon": "gemini-4-argon"}
STEP_LABEL = {"none": "1 no search (panel)", "d2": "2 Stage 2D keyword search (panel)", "e2": "3 Stage 2E improved search (panel)",
              "f2": "4 Stage 2F router + self-test (panel)"}


def main() -> Path:
    out = S.ROOT / "figure_data"
    out.mkdir(exist_ok=True)
    rows = []
    d = json.loads(F2.read_text())
    for g in d["gap"]:
        if g["g"] != "excl. CRUXEval (230)":
            continue
        for k in ("none", "d2", "e2", "f2"):
            rows.append({"step": STEP_LABEL[k], "item_set": "panel excl. CRUXEval", "n": g["n"], "local": g["m"], "closed": CLOSED_NAMES[g["c"]],
                         "gap": g["gaps"][k], "lo": g["lo"] if k == "f2" else "", "hi": g["hi"] if k == "f2" else "", "source": str(F2)})
    s3 = S.ROOT / "reports" / "STEP3_RESULTS.json"
    if s3.exists():
        r3 = json.loads(s3.read_text())
        for g in r3["gaps"]:
            for key, lab in (("gap_none_none", "5a Stage 3 course questions: no search either side"),
                             ("gap_closednone_localcourse", "5b Stage 3 course questions: local course search vs closed no search"),
                             ("gap_course_course", "5c Stage 3 course questions: course passages on both sides")):
                if key in g:
                    rows.append({"step": lab, "item_set": "Step 3 course QA (test)", "n": g["n"], "local": g["local"], "closed": g["closed"],
                                 "gap": g[key][0], "lo": g[key][1], "hi": g[key][2], "source": str(s3)})
    s4 = S.ROOT / "reports" / "STEP4_RESULTS.json"
    if s4.exists():
        r4 = json.loads(s4.read_text())
        for t in r4["tests"]["family2"]:
            # label "H4-3 <closed> none − <local> router"
            parts = t["label"].split()
            rows.append({"step": "6 Stage 3 TA questions: local router setup vs closed no search", "item_set": "Step 4 TA (test)", "n": t["n"],
                         "local": parts[4], "closed": parts[1], "gap": t["diff"], "lo": t["lo"], "hi": t["hi"], "source": str(s4)})
    dest = out / "headline_gap_by_step.csv"
    with dest.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["step", "item_set", "n", "local", "closed", "gap", "lo", "hi", "source"])
        w.writeheader()
        w.writerows(rows)
    (out / "README.md").write_text(
        "# figure_data\n\nCSV inputs for the Stage 3 figures. Every row names its source file.\n\n"
        "- `headline_gap_by_step.csv`: closed-minus-local accuracy gap (fraction; positive = closed model ahead) step by step. "
        "Panel rows (steps 1-4) share the same 230 questions; Stage 3 rows (5-6) are on their own question sets, so compare "
        "within a step, not across item sets. CIs: paired bootstrap 95% (10,000 resamples, seed 2026); blank where the source has none.\n"
        "- `step3_accuracy_test.csv`, `step3_gaps_test.csv`: Step 3 accuracy and gaps.\n"
        "- `step4_accuracy.csv`, `step4_gaps.csv`: Step 4 TA accuracy and gaps.\n"
        "- `step5_end_to_end.csv`: Step 5 router vs fixed policies.\n"
        "- `step7_energy_cost.csv`: energy and cost per 1,000 answers.\n")
    print(f"{dest}: {len(rows)} rows")
    return dest


if __name__ == "__main__":
    main()
