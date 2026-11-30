"""Stage 3 Step 3: build the course-material indexes with the frozen Stage 2D/2E settings, and a search object that is the
frozen Stage 2E retriever (retriever_e.Search, unchanged code) pointed at these indexes.

BM25: Pyserini 2.4.0 JsonCollection, DefaultLuceneDocumentGenerator, --storeRaw (Stage 2D build_index.sh), k1 0.9 b 0.4.
Dense: bge-small-en-v1.5 (same pinned local files), passage text = "contents" (title + newline + passage), no instruction
prefix, CLS pooling, L2-normalised, max 512 tokens, fp16 on a T1000 (as embed_wiki.py), stored float16, loaded into a
faiss IndexFlatIP float32 (as build_faiss.py).

    cd /tmp && /data/stage2e/venv/bin/python -I -B -W ignore course_index.py build /data/stage3/course_index
    cd /tmp && /data/stage2e/venv/bin/python -I -B -W ignore course_index.py smoke /data/stage3/course_index
"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True
import hashlib
import json
import os
import subprocess
import time
from pathlib import Path

E_CODE = Path("/data/morgan-stage2/local/stage2e")
sys.path.insert(0, str(E_CODE))
import retriever_e as RE  # noqa: E402  (sets CUDA_VISIBLE_DEVICES=0,2, offline HF, JAVA_HOME)

PYSERINI_PY = "/data/stage2d/venv-pyserini/bin/python"


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def build(d: Path) -> None:
    t0 = time.time()
    lucene = d / "lucene"
    if not (lucene / "segments_1").exists() and not any(lucene.glob("segments_*")):
        env = {**os.environ, "CUDA_VISIBLE_DEVICES": "", "JAVA_TOOL_OPTIONS": "-Xms1g -Xmx8g"}
        subprocess.run([PYSERINI_PY, "-I", "-m", "pyserini.index.lucene", "--collection", "JsonCollection", "--input",
                        str(d / "collection"), "--index", str(lucene), "--generator", "DefaultLuceneDocumentGenerator",
                        "--threads", "8", "--storeRaw"], check=True, env=env, cwd="/tmp")
    t1 = time.time()
    import faiss
    import numpy as np
    import torch
    from transformers import AutoModel, AutoTokenizer
    rows = [json.loads(l) for l in (d / "collection" / "passages.jsonl").read_text().split("\n") if l.strip()]
    tok = AutoTokenizer.from_pretrained(RE.EMBEDDER, local_files_only=True)
    enc = AutoModel.from_pretrained(RE.EMBEDDER, local_files_only=True, trust_remote_code=False).to("cuda:0").half().eval()
    vecs = []
    with torch.inference_mode():
        for i in range(0, len(rows), 64):
            b = tok([r["contents"] for r in rows[i:i + 64]], padding=True, truncation=True, max_length=512, return_tensors="pt").to("cuda:0")
            v = enc(**b).last_hidden_state[:, 0]
            vecs.append(torch.nn.functional.normalize(v.float(), dim=-1).half().cpu().numpy())
    emb = np.concatenate(vecs)
    dense = d / "dense"
    dense.mkdir(exist_ok=True)
    np.save(dense / "emb.f16.npy", emb)
    index = faiss.IndexFlatIP(emb.shape[1])
    index.add(emb.astype(np.float32))
    faiss.write_index(index, str(dense / "flat_ip.faiss"))
    (dense / "ids.txt").write_text("\n".join(r["id"] for r in rows))
    # sanity: every passage's own vector is its nearest neighbour
    _, nn = index.search(emb.astype(np.float32), 1)
    self_nn = float((nn[:, 0] == np.arange(len(rows))).mean())
    info = {"built": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "passages": len(rows),
            "collection_sha256": sha(d / "collection" / "passages.jsonl"), "bm25_seconds": round(t1 - t0, 1),
            "dense_seconds": round(time.time() - t1, 1), "dim": int(emb.shape[1]), "faiss": faiss.__version__,
            "index_type": "IndexFlatIP (exact), float32", "embed_dtype": "float16 (T1000, PCI 0)",
            "sanity_self_nn_rate": self_nn, "ids_sha256": sha(dense / "ids.txt"),
            "faiss_sha256": sha(dense / "flat_ip.faiss"), "embedder": RE.EMBEDDER, "reranker": RE.RERANKER,
            "bm25": {"k1": 0.9, "b": 0.4, "generator": "DefaultLuceneDocumentGenerator", "storeRaw": True},
            "retriever_e_sha256": sha(E_CODE / "retriever_e.py")}
    (d / "INDEX_INFO.json").write_text(json.dumps(info, indent=1))
    print(json.dumps(info, indent=1))


class CourseSearch(RE.Search):
    """The frozen Stage 2E Search with the course indexes. Code identical; only the three index paths differ."""

    def __init__(self, d: Path, **kw):
        old = (RE.LUCENE, RE.DENSE_DIR)
        RE.LUCENE, RE.DENSE_DIR = str(d / "lucene"), d / "dense"
        try:
            super().__init__(**kw)
        finally:
            RE.LUCENE, RE.DENSE_DIR = old


def smoke(d: Path) -> None:
    S = CourseSearch(d)
    cfg = {"method": "hybrid", "depth": 100, "rewrite": False, "rerank": True, "rerank_depth": 50, "keep": 20}
    for q in ["How does an ArrayStack grow its backing array?", "What is a scapegoat tree?",
              "Who won the 1998 FIFA World Cup?"]:
        ranked, info = RE.candidates(S, q, [], cfg)
        print(q, "->", [(p["docid"], p["rerank_score"]) for p in ranked[:3]], info["timing"]["total_s"])


if __name__ == "__main__":
    {"build": build, "smoke": smoke}[sys.argv[1]](Path(sys.argv[2]))
