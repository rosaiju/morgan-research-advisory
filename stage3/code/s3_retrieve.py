"""Ranked candidates for Stage 3 items with the FROZEN Stage 2E search (RETRIEVAL_CONFIG.json unchanged; refuses if it or
its hashed code changed), on either corpus:
  --corpus wiki   : the Stage 2D/2E Wikipedia indexes (unchanged);
  --corpus course : the course indexes built by course_index.py with the same settings (CourseSearch = same code).
Copy of Stage 2G b_retrieve.py with the corpus and the aux field (which rewrites to use) as arguments. T1000s/CPU only.
    cd /tmp && /data/stage2e/venv/bin/python -I -B -W ignore s3_retrieve.py --corpus C --model M --items F --aux F --queries-key K --out F
"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True
import argparse
import hashlib
import json
import time
from pathlib import Path

E_CODE = Path("/data/morgan-stage2/local/stage2e")
sys.path.insert(0, str(E_CODE))
sys.path.insert(0, "/data/morgan-stage2/local/stage2d")
sys.path.insert(0, str(Path(__file__).resolve().parent))
import retriever_e as RE  # noqa: E402
import retrieval as RT2D  # noqa: E402

E2 = Path("/data/stage2e")
COURSE = Path("/data/stage3/course_index")


def frozen() -> tuple[dict, str]:
    b = (E2 / "RETRIEVAL_CONFIG.json").read_bytes()
    sha = hashlib.sha256(b).hexdigest()
    if sha != (E2 / "RETRIEVAL_CONFIG.json.sha256").read_text().split()[0]:
        raise SystemExit("REFUSED: RETRIEVAL_CONFIG.json does not match its frozen SHA-256")
    cfg = json.loads(b)
    for f, h in cfg["code"].items():
        if hashlib.sha256((E_CODE / f).read_bytes()).hexdigest() != h:
            raise SystemExit(f"REFUSED: {f} changed after the freeze")
    return cfg, sha


def jl(p):
    return [json.loads(l) for l in Path(p).read_text(encoding="utf-8").split("\n") if l.strip()] if Path(p).exists() else []


def main():
    ap = argparse.ArgumentParser()
    for k in ("corpus", "model", "items", "aux", "queries-key", "out"):
        ap.add_argument(f"--{k}", required=True)
    a = ap.parse_args()
    cfg, sha = frozen()
    r = cfg["retrieval"]
    aux = {x["item_id"]: x for x in jl(a.aux)}
    items = jl(a.items)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    done = {x["item_id"] for x in jl(out)}
    if all(i["item_id"] in done for i in items):
        print("nothing to do")
        return
    t0 = time.time()
    if a.corpus == "wiki":
        S = RE.Search(dense=True, reranker=True)
        index_sha = "stage2e"
    else:
        from course_index import CourseSearch
        S = CourseSearch(COURSE, dense=True, reranker=True)
        index_sha = json.loads((COURSE / "INDEX_INFO.json").read_text())["faiss_sha256"]
    load_s = round(time.time() - t0, 1)
    bp = RT2D.benchmark_boilerplate()
    with out.open("a") as f:
        for it in items:
            if it["item_id"] in done:
                continue
            q = RT2D.query_text(it, bp)
            rw = aux[it["item_id"]][a.queries_key] if r.get("rewrite") else []
            ranked, info = RE.candidates(S, q, rw, r)
            S._rr_cache.clear()
            f.write(json.dumps({"item_id": it["item_id"], "benchmark": it["benchmark"], "model": a.model, "corpus": a.corpus,
                                "config_sha256": sha, "index": index_sha, "queries": info["queries"], "cands": ranked,
                                "timing": info["timing"], "search_load_s": load_s}, ensure_ascii=False) + "\n")
            f.flush()
            print(it["item_id"], info["timing"]["total_s"], flush=True)
    print("wrote", out)


if __name__ == "__main__":
    main()
