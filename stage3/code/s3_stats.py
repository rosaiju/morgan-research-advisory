"""Statistics exactly as in every earlier stage (same algorithms as local/stage2b/report_stage2b.py and
stage2i/code/stats_i.py): Wilson 95% interval for one accuracy; paired bootstrap 95% CI (10,000 resamples, seed 2026)
of the mean paired difference; exact McNemar (two-sided binomial on the discordant pairs); Holm within a table."""
from __future__ import annotations

import math

import numpy as np
from scipy.stats import binomtest

SEED = 2026
N_BOOT = 10_000


def wilson(k: int, n: int, z: float = 1.959963984540054) -> tuple[float, float]:
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def paired_bootstrap(a, b, n_boot: int = N_BOOT, seed: int = SEED) -> tuple[float, float, float]:
    x = np.asarray(a, float) - np.asarray(b, float)
    if len(x) == 0:
        return (float("nan"),) * 3
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(x), size=(n_boot, len(x)))
    boots = x[idx].mean(axis=1)
    return float(x.mean()), float(np.percentile(boots, 2.5)), float(np.percentile(boots, 97.5))


def mcnemar_exact(a, b) -> tuple[int, int, float]:
    b10 = sum(1 for x, y in zip(a, b) if x and not y)
    b01 = sum(1 for x, y in zip(a, b) if y and not x)
    n = b10 + b01
    return b10, b01, (1.0 if n == 0 else float(binomtest(b10, n, 0.5, alternative="two-sided").pvalue))


def holm(pvals: list[float]) -> list[float]:
    m = len(pvals)
    order = sorted(range(m), key=lambda i: pvals[i])
    adj, running = [0.0] * m, 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (m - rank) * pvals[i]))
        adj[i] = running
    return adj


def diff_of_diffs(a1, b1, a2, b2, n_boot: int = N_BOOT, seed: int = SEED) -> tuple[float, float, float]:
    """Bootstrap CI of (a1 - b1) - (a2 - b2), paired by item (change in a gap)."""
    x = (np.asarray(a1, float) - np.asarray(b1, float)) - (np.asarray(a2, float) - np.asarray(b2, float))
    if len(x) == 0:
        return (float("nan"),) * 3
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(x), size=(n_boot, len(x)))
    boots = x[idx].mean(axis=1)
    return float(x.mean()), float(np.percentile(boots, 2.5)), float(np.percentile(boots, 97.5))


def pct(x: float) -> str:
    return "–" if x != x else f"{100 * x:.1f}"


def acc_row(correct: list[bool]) -> dict:
    k, n = sum(map(bool, correct)), len(correct)
    lo, hi = wilson(k, n)
    return {"k": k, "n": n, "acc": k / n if n else float("nan"), "lo": lo, "hi": hi}


def paired_rows(pairs: list[tuple[str, list[bool], list[bool]]]) -> list[dict]:
    """pairs: (label, a, b) with a, b aligned by item. Returns rows with diff, CI, b/c, exact p and Holm p over the list."""
    rows = []
    for label, a, b in pairs:
        d, lo, hi = paired_bootstrap(a, b)
        x, y, p = mcnemar_exact(a, b)
        rows.append({"label": label, "n": len(a), "a": sum(a) / len(a) if a else float("nan"),
                     "b": sum(b) / len(b) if b else float("nan"), "diff": d, "lo": lo, "hi": hi, "b10": x, "b01": y, "p": p})
    for r, h in zip(rows, holm([r["p"] for r in rows])):
        r["holm_p"] = h
    return rows
