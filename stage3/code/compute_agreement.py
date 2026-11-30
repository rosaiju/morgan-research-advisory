"""Human vs AI-judge agreement for the Stage 3 spot-check files (standard library only).

    python3 compute_agreement.py                 # every spot-check file in /data/stage3/human_check that has entries
    python3 compute_agreement.py FILE.csv ...    # specific files

Per file: the AI verdict column is compared with `human_verdict`. Values accepted (case-insensitive):
correct / incorrect / unclear (also yes / no, right / wrong, supported / unsupported, 1 / 0).
`unclear` and empty rows are counted but left out of agreement and kappa.
Output: n filled, agreement % with a Wilson 95% CI, Cohen's kappa, the 2x2 table, the disagreeing rows.
A JSON summary is written next to each file as <name>.agreement.json.
"""
from __future__ import annotations

import csv
import json
import math
import sys
from pathlib import Path

HC = Path("/data/stage3/human_check")
AI_COLUMN = {  # file -> column holding the AI-side verdict
    "sample_40.csv": "judge_verdict",
    "course_qa_spotcheck.csv": "auto_verdict",
    "ta_spotcheck.csv": "judge_verdict",
    "router_spotcheck.csv": "router_correct_by_label",
}
POS = {"correct", "yes", "y", "right", "supported", "true", "1", "c"}
NEG = {"incorrect", "no", "n", "wrong", "unsupported", "false", "0", "i"}
UNC = {"unclear", "unsure", "?", "u"}


def norm(v: str | None) -> str | None:
    v = (v or "").strip().lower()
    if v in POS:
        return "correct"
    if v in NEG:
        return "incorrect"
    if v in UNC:
        return "unclear"
    return None if not v else "invalid"


def wilson(k: int, n: int, z: float = 1.959964) -> tuple[float, float]:
    if n == 0:
        return float("nan"), float("nan")
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return c - h, c + h


def kappa(pairs: list[tuple[str, str]]) -> float:
    n = len(pairs)
    if n == 0:
        return float("nan")
    po = sum(a == b for a, b in pairs) / n
    cats = {"correct", "incorrect"}
    pe = sum((sum(a == c for a, _ in pairs) / n) * (sum(b == c for _, b in pairs) / n) for c in cats)
    return float("nan") if pe == 1 else (po - pe) / (1 - pe)


def analyse(path: Path) -> dict | None:
    rows = list(csv.DictReader(path.open(encoding="utf-8-sig", newline="")))
    col = AI_COLUMN.get(path.name)
    if col is None or (rows and col not in rows[0]):
        col = next((c for c in ("judge_verdict", "auto_verdict", "ai_verdict") if rows and c in rows[0]), None)
    if col is None:
        print(f"{path.name}: no AI verdict column found; skipped")
        return None
    filled = [r for r in rows if (r.get("human_verdict") or "").strip()]
    invalid = [r for r in filled if norm(r["human_verdict"]) == "invalid"]
    unclear = [r for r in filled if norm(r["human_verdict"]) == "unclear"]
    usable = [r for r in filled if norm(r["human_verdict"]) in ("correct", "incorrect") and norm(r[col]) in ("correct", "incorrect")]
    pairs = [(norm(r[col]), norm(r["human_verdict"])) for r in usable]
    agree = sum(a == b for a, b in pairs)
    lo, hi = wilson(agree, len(pairs))
    tab = {f"ai_{a}|human_{b}": sum(1 for x, y in pairs if x == a and y == b)
           for a in ("correct", "incorrect") for b in ("correct", "incorrect")}
    dis = [{"id": r.get("id"), "ai": norm(r[col]), "human": norm(r["human_verdict"]), "notes": r.get("notes", "")}
           for r in usable if norm(r[col]) != norm(r["human_verdict"])]
    res = {"file": str(path), "ai_column": col, "rows": len(rows), "filled": len(filled), "unclear": len(unclear),
           "invalid": len(invalid), "used": len(pairs), "agree": agree,
           "agreement": agree / len(pairs) if pairs else None, "agreement_wilson95": [lo, hi] if pairs else None,
           "cohen_kappa": kappa(pairs) if pairs else None, "table": tab, "disagreements": dis}
    print(f"\n== {path.name}  (AI column: {col})")
    print(f"rows {len(rows)}, filled {len(filled)}, unclear {len(unclear)}, invalid {len(invalid)}, used {len(pairs)}")
    if pairs:
        print(f"agreement {agree}/{len(pairs)} = {100 * agree / len(pairs):.1f}%  (Wilson 95% CI {100 * lo:.1f}–{100 * hi:.1f}%)")
        print(f"Cohen's kappa {res['cohen_kappa']:.3f}")
        print("table (AI x human):", tab)
        for d in dis:
            print(f"  disagree {d['id']}: AI {d['ai']}, human {d['human']}  {d['notes']}")
    for r in invalid:
        print(f"  unreadable human_verdict in {r.get('id')}: {r['human_verdict']!r}")
    out = path.with_suffix(".agreement.json")
    out.write_text(json.dumps(res, indent=1))
    return res


def main() -> None:
    files = [Path(a) for a in sys.argv[1:]] or [HC / f for f in AI_COLUMN if (HC / f).exists()]
    any_done = False
    for f in files:
        rows = list(csv.DictReader(f.open(encoding="utf-8-sig", newline="")))
        if not any((r.get("human_verdict") or "").strip() for r in rows):
            print(f"{f.name}: human_verdict is still empty; nothing to compute")
            continue
        any_done |= analyse(f) is not None
    if not any_done:
        print("\nNo filled-in file yet. Fill the human_verdict column (see HOW_TO_CHECK.md) and run again.")


if __name__ == "__main__":
    main()
