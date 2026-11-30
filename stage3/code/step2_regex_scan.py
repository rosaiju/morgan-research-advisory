"""Stage 3 Step 2: extra secret / personal-data scan over EVERY blob in git history (all refs) and the working tree,
for things gitleaks' default rules do not flag: e-mail addresses, IPv4 addresses, provider key shapes, .env-style
assignments, private keys, and the literal values of the keys in /data/stage2b/.env (compared, never printed).

    python3 -I step2_regex_scan.py REPO OUT.json
Findings are written with the matched value REDACTED except for e-mail addresses and IPs (which the owner must see
to decide). Key values are never written.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

PATTERNS = {
    "email": re.compile(rb"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    "ipv4": re.compile(rb"(?<![\d.])(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)(?![\d.])"),
    "anthropic_key": re.compile(rb"sk-ant-[A-Za-z0-9_-]{20,}"),
    "openai_key": re.compile(rb"sk-(?:proj-)?[A-Za-z0-9_-]{30,}"),
    "google_key": re.compile(rb"AIza[0-9A-Za-z_-]{35}"),
    "hf_token": re.compile(rb"hf_[A-Za-z0-9]{30,}"),
    "github_token": re.compile(rb"gh[pousr]_[A-Za-z0-9]{36,}"),
    "private_key": re.compile(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "env_assignment_with_value": re.compile(rb"(?m)^\s*(?:export\s+)?[A-Z][A-Z0-9_]*(?:KEY|TOKEN|SECRET|PASSWORD)\s*=\s*[^\s#\"'$<{][^\s]{7,}"),
    "password_word": re.compile(rb"(?i)password\s*[:=]\s*[^\s,;]{4,}"),
}
ENV_FILES = [Path("/data/stage2b/.env"), Path("/data/stage2b/.env.save")]


def env_values() -> dict[str, bytes]:
    vals = {}
    for f in ENV_FILES:
        if f.exists():
            for line in f.read_text().splitlines():
                if "=" in line and not line.strip().startswith("#"):
                    k, v = line.split("=", 1)
                    v = v.strip().strip('"').strip("'")
                    if len(v) >= 12:  # skip short values such as prices
                        vals[f"{f.name}:{k.strip()}"] = v.encode()
    return vals


def git(repo: str, *a: str, inp: bytes | None = None) -> bytes:
    return subprocess.run(["git", "-C", repo, *a], input=inp, capture_output=True, check=True).stdout


def main() -> None:
    repo, out = sys.argv[1], Path(sys.argv[2])
    objs = git(repo, "rev-list", "--all", "--objects").decode().splitlines()
    path_of = defaultdict(set)
    for line in objs:
        parts = line.split(" ", 1)
        if len(parts) == 2:
            path_of[parts[0]].add(parts[1])
    blobs = [l.split()[0] for l in git(repo, "cat-file", "--batch-check=%(objectname) %(objecttype)",
                                        inp="\n".join(l.split()[0] for l in objs).encode()).decode().splitlines()
             if l.endswith(" blob")]
    secrets = env_values()
    findings = []
    for b in blobs:
        data = git(repo, "cat-file", "-p", b)
        paths = sorted(path_of.get(b, {"?"}))
        for name, rx in PATTERNS.items():
            for m in rx.finditer(data):
                v = m.group(0)
                shown = v.decode(errors="replace") if name in ("email", "ipv4") else f"<redacted {len(v)} chars>"
                findings.append({"source": "history", "blob": b, "paths": paths, "rule": name, "match": shown,
                                 "line": data[:m.start()].count(b"\n") + 1})
        for k, v in secrets.items():
            if v in data:
                findings.append({"source": "history", "blob": b, "paths": paths, "rule": "LIVE_ENV_VALUE", "match": f"value of {k}"})
    # commits that introduced each flagged path (for fix steps)
    for f in findings:
        f["commits"] = sorted({c for p in f["paths"] if p != "?" for c in
                               git(repo, "log", "--all", "--format=%h", "--", p).decode().split()})[:20]
    out.write_text(json.dumps({"n_blobs": len(blobs), "n_env_values_checked": len(secrets), "findings": findings}, indent=1))
    agg = defaultdict(set)
    for f in findings:
        agg[(f["rule"], f["match"])].update(f["paths"])
    for (r, m), ps in sorted(agg.items()):
        print(r, m, "|", ", ".join(sorted(ps))[:200])
    print("blobs", len(blobs), "env values checked", len(secrets), "findings", len(findings))


if __name__ == "__main__":
    main()
