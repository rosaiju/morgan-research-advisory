"""Stage 3 shared setup on top of the frozen Stage 2B panel / 2E / 2F / 2G modules (imported read-only; no .pyc written).

- PANEL_ROOT=/data/stage3/panel_root (byte-identical read-only copies of the panel MODEL_REGISTRY.json and subset_250.json,
  checked at import; own GPU lock .gpu.lock there). Port 8201; CPU tokenizer servers 8202/8203.
- Frozen local setup (unchanged): llama.cpp b11349, Q4_K_M GGUFs pinned by SHA-256, official templates, -fa on,
  -ctk/-ctv q8_0, 16,384 thinking + 2,048 answer tokens, n_ctx 23,552, Stage 2 seed rule, one request at a time.
- Global API ledger: /data/stage3/api_ledger.jsonl; hard cap $40 over all providers (guard before every call).
"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import fcntl
import hashlib
import json
import os
import shutil
import subprocess
import time
import urllib.request
from pathlib import Path

ROOT = Path("/data/stage3")
PANEL_ROOT = ROOT / "panel_root"
os.environ["PANEL_ROOT"] = str(PANEL_ROOT)
os.environ["PANEL_PORT"] = os.environ.get("STAGE3_PORT", "8201")
PANEL_SRC = Path("/data/stage2b-panel")
PANEL_ROOT.mkdir(parents=True, exist_ok=True)
for _f in ("MODEL_REGISTRY.json", "subset_250.json"):
    _d = PANEL_ROOT / _f
    if not _d.exists():
        shutil.copyfile(PANEL_SRC / _f, _d)
        os.chmod(_d, 0o444)
    assert hashlib.sha256(_d.read_bytes()).hexdigest() == hashlib.sha256((PANEL_SRC / _f).read_bytes()).hexdigest(), _f

HERE = Path(__file__).resolve().parent
LOCAL = Path("/data/morgan-stage2/local")
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(LOCAL / "stage2b_panel"))
sys.path.insert(0, str(LOCAL / "stage2d"))
sys.path.insert(1, str(LOCAL / "stage2e"))
sys.path.append("/data/stage2f/code")   # router (pure functions)
sys.path.append("/data/stage2g/code")   # api_models_g (prices, OpenAI/DeepSeek callers)
import panel_common as P  # noqa: E402
import retrieval as RT2D  # noqa: E402
import llm_e as L  # noqa: E402
import prompt_e as PE  # noqa: E402
import fit_e  # noqa: E402
import gate_e  # noqa: E402

C, gen = P.C, P.gen
import run_stage2b as R  # noqa: E402

E2, F2, G2 = Path("/data/stage2e"), Path("/data/stage2f"), Path("/data/stage2g")
QWEN, ORN = "qwen3.8-27b", "ornith-1.5-35b-a3b"
LOCAL_MODELS = [ORN, QWEN]
API_MODELS = {"claude": "claude-opus-5-5", "gemini": "gemini-4-argon", "openai": "gpt-6.1-sol", "deepseek": "deepseek-v4-pro"}
DISPLAY = {ORN: "Ornith-1.5-35B-A3B", QWEN: "Qwen3.8-27B", "claude-opus-5-5": "Claude Opus 5.5",
           "gemini-4-argon": "Gemini 4 Argon", "gpt-6.1-sol": "GPT-6.1 Sol", "deepseek-v4-pro": "DeepSeek V4 Pro"}
COURSE_INDEX = ROOT / "course_index"
E_PY = "/data/stage2e/venv/bin/python"
B_PY = "/data/stage2b/venv/bin/python"


def log(msg: str) -> None:
    print(f"[{C.now()}] {msg}", flush=True)


def note(file: str, text: str) -> None:
    with (ROOT / file).open("a", encoding="utf-8") as f:
        f.write(f"\n- **{C.now()}** {text}\n")


def read_jsonl(p) -> list[dict]:
    return C.read_jsonl(Path(p))


def by_id(p, key: str = "item_id") -> dict[str, dict]:
    out: dict = {}
    for r in C.read_jsonl(Path(p)):
        if r.get(key) and r[key] not in out:
            out[r[key]] = r
    return out


def write_jsonl(p: Path, rows: list[dict], readonly: bool = False) -> str:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")
    if readonly:
        os.chmod(tmp, 0o444)
    os.replace(tmp, p)
    return C.sha256_file(p)


def model_cfg(model: str) -> dict:
    return P.model_cfg(model) if model in P.registry()["models"] else C.CONFIG["models"][model]


def n_ctx(model: str) -> int:
    return P.spec(model)["n_ctx"] if model in P.registry()["models"] else C.n_ctx(model)


def prompt_room(model: str) -> int:
    return n_ctx(model) - C.MAX_TOKENS  # 23,552 - 18,560 = 4,992


def gguf_and_template(model: str) -> tuple[str, str]:
    """As g_common: panel models from the registry; Qwen from the frozen Stage 2 config + pins."""
    if model in P.registry()["models"]:
        s = P.spec(model)
        return s["gguf_path"], s["template_path"]
    return (str(Path(os.environ.get("MORGAN_MODEL_DIR", "/data/models")) / C.PINS[model]["file"]),
            str(C.S2COPY / C.CONFIG["models"][model]["template_file"]))


def model_meta(model: str) -> dict:
    if model in P.registry()["models"]:
        s = P.spec(model)
        return {"llama_build": s["llama_build"], "quant": s["quant"], "gguf": s["gguf_path"]}
    return {"llama_build": "b11349 (fb4b2737a, frozen Stage 2)", "quant": "Q4_K_M", "gguf": gguf_and_template(model)[0]}


def make_item(item_id: str, benchmark: str, question: str, reference: str, category: str = "", scoring: str = "judge_simpleqa",
              meta: dict | None = None) -> dict:
    """Stage 2B item format; the question is the only user message (as SimpleQA)."""
    it = {"item_id": item_id, "benchmark": benchmark, "tier": 1, "category": category,
          "messages": [{"role": "user", "content": question}], "reference": {"answer": reference}, "scoring": scoring,
          "meta": meta or {}, "prompt": question}
    it["item_sha256"] = C.sha256_text(json.dumps(it, ensure_ascii=False, sort_keys=True))
    return it


# ----------------------------------------------------------------------------- freeze helpers

def freeze(path: Path, cfg: dict, code_files: list[str] | None = None) -> str:
    if path.exists():
        raise SystemExit(f"already frozen: {path}")
    if code_files:
        cfg = {**cfg, "code_sha256": {f: C.sha256_file(HERE / f) for f in code_files}}
    path.write_text(json.dumps(cfg, indent=1, ensure_ascii=False))
    os.chmod(path, 0o444)
    sha = C.sha256_file(path)
    sp = Path(str(path) + ".sha256")
    sp.write_text(f"{sha}  {path.name}\n")
    os.chmod(sp, 0o444)
    return sha


def load_frozen(path: Path) -> tuple[dict, str]:
    sha = C.sha256_file(path)
    if sha != Path(str(path) + ".sha256").read_text().split()[0]:
        raise SystemExit(f"REFUSED: {path.name} does not match its frozen SHA-256")
    cfg = json.loads(path.read_text())
    for f, h in cfg.get("code_sha256", {}).items():
        if C.sha256_file(HERE / f) != h:
            raise SystemExit(f"REFUSED: {f} changed after the freeze of {path.name}")
    return cfg, sha


# ----------------------------------------------------------------------------- CPU tokenizer servers (as 2E/2F/2G)

class TokServers:
    PORTS = {QWEN: 8202, ORN: 8203}

    def __init__(self, models=None):
        self.models = models or LOCAL_MODELS
        self.procs: dict = {}
        self.cache: dict = {}

    def start(self):
        (ROOT / "logs").mkdir(exist_ok=True)
        for m in self.models:
            g, tpl = gguf_and_template(m)
            args = [str(C.llm_server.BIN), "-m", g, "--chat-template-file", tpl, "--jinja", "-c", "8192",
                    "-ngl", "0", "-np", "1", "-t", "8", "--port", str(self.PORTS[m]), "--host", "127.0.0.1"]
            lf = open(ROOT / "logs" / f"tok_server_{m}.log", "w")
            self.procs[m] = subprocess.Popen(args, stdout=lf, stderr=subprocess.STDOUT, env={**os.environ, "CUDA_VISIBLE_DEVICES": ""})
        for m in self.models:
            for _ in range(900):
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{self.PORTS[m]}/health", timeout=5) as r:
                        if json.load(r).get("status") == "ok":
                            break
                except Exception:  # noqa: BLE001
                    pass
                if self.procs[m].poll() is not None:
                    raise RuntimeError(f"tokenizer server {m} exited")
                time.sleep(1)
        return self

    def stop(self):
        for p in self.procs.values():
            p.terminate()
            try:
                p.wait(60)
            except subprocess.TimeoutExpired:
                p.kill()

    def __enter__(self):
        return self.start()

    def __exit__(self, *a):
        self.stop()

    def _post(self, m, path, body):
        req = urllib.request.Request(f"http://127.0.0.1:{self.PORTS[m]}{path}", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=600) as r:
            return json.load(r)

    def count(self, m: str, messages: list[dict], kwargs: dict | None = None) -> int:
        kwargs = model_cfg(m)["chat_template_kwargs"] if kwargs is None else kwargs
        key = (m, C.sha256_text(json.dumps([messages, kwargs], ensure_ascii=False, sort_keys=True)))
        if key not in self.cache:
            txt = self._post(m, "/apply-template", {"messages": messages, "chat_template_kwargs": kwargs})["prompt"]
            self.cache[key] = len(self._post(m, "/tokenize", {"content": txt, "add_special": False, "parse_special": True})["tokens"])
        return self.cache[key]


# ----------------------------------------------------------------------------- global API ledger ($40 hard cap)

LEDGER = ROOT / "api_ledger.jsonl"
CAP_TOTAL = 40.0
_LEDGER_LOCK = ROOT / ".ledger.lock"


class CapReached(Exception):
    pass


def load_env() -> None:
    from dotenv import load_dotenv
    load_dotenv("/data/stage2b/.env")


def _ledger_rows() -> list[dict]:
    return C.read_jsonl(LEDGER)


def spent_total(include_reserved: bool = False) -> float:
    """Sum of measured costs; with include_reserved, plus the worst case of every call that is still in flight
    (a reservation without its settled record; a crashed process leaves its reservation counted: conservative)."""
    rows = _ledger_rows()
    tot = sum(r.get("cost_usd") or 0.0 for r in rows if r.get("type", "call") == "call")
    if include_reserved:
        settled = {r.get("call_id") for r in rows if r.get("type", "call") == "call"}
        tot += sum(r["worst_case_usd"] for r in rows if r.get("type") == "reserve" and r["call_id"] not in settled)
    return tot


def spent_by_provider() -> dict[str, float]:
    out: dict = {}
    for r in _ledger_rows():
        if r.get("type", "call") == "call":
            out[r["provider"]] = out.get(r["provider"], 0.0) + (r.get("cost_usd") or 0.0)
    return out


def api_call(provider: str, messages: list[dict], purpose: str, call=None) -> dict:
    """One closed-model call with the frozen Stage 2G settings, behind the global cap guard.
    Under a file lock: if measured spend + in-flight worst cases + this call's worst case > $40, raise CapReached;
    else write a reservation. After the call: write the measured cost (failed calls: $0, error recorded)."""
    import api_models_g as AM
    import uuid
    model = API_MODELS[provider]
    call = call or AM.caller(provider, model)
    wc = AM.worst_case_usd(model, provider, messages)
    cid = uuid.uuid4().hex
    with open(_LEDGER_LOCK, "a+") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        s = spent_total(include_reserved=True)
        if s + wc > CAP_TOTAL:
            raise CapReached(f"spent+in-flight ${s:.4f} + worst case ${wc:.4f} > cap ${CAP_TOTAL:.2f} ({provider}, {purpose})")
        C.append_jsonl(LEDGER, {"type": "reserve", "call_id": cid, "ts": C.now(), "provider": provider, "purpose": purpose,
                                "worst_case_usd": round(wc, 6)})
    t0 = time.time()
    try:
        g = call(messages)
    except Exception as e:  # noqa: BLE001
        C.append_jsonl(LEDGER, {"type": "call", "call_id": cid, "ts": C.now(), "provider": provider, "model": model,
                                "purpose": purpose, "ok": False, "error": repr(e)[:500], "cost_usd": 0.0})
        write_costs_md()
        raise
    cost = round(AM.cost_usd(model, provider, g, t0), 6)
    g["cost_usd"] = cost
    C.append_jsonl(LEDGER, {"type": "call", "call_id": cid, "ts": C.now(), "provider": provider, "model": model,
                            "purpose": purpose, "ok": True, "prompt_tokens": g.get("prompt_tokens"),
                            "completion_tokens": g.get("completion_tokens"), "price_usd_per_mtok": AM.price(model, provider, t0),
                            "cost_usd": cost, "status": g.get("status")})
    write_costs_md()
    return g


def write_costs_md() -> None:
    rows = [r for r in _ledger_rows() if r.get("type", "call") == "call"]
    by: dict = {}
    for r in rows:
        k = (r["provider"], r["purpose"].split(":")[0])
        x = by.setdefault(k, {"calls": 0, "ok": 0, "usd": 0.0})
        x["calls"] += 1
        x["ok"] += bool(r.get("ok"))
        x["usd"] += r.get("cost_usd") or 0.0
    lines = ["# Stage 3 — API spend (USD)", "",
             f"Hard cap **${CAP_TOTAL:.2f}** total over all providers. Guard before every call: if spent + the call's worst case "
             "(prompt characters / 2 input tokens + the full 18,560-token output cap) > cap, the call is not made and this is logged. "
             "Prices: Stage 2G table (`/data/stage2g/code/api_models_g.py` PRICES, official pricing pages read 2026-11-13; "
             "Gemini 4 Argon doubles from 2026-12-01; DeepSeek off-peak discount by UTC hour). Ledger: `/data/stage3/api_ledger.jsonl` "
             "(one line per call). This file is regenerated from the ledger after every call.", "",
             f"**Total spent: ${spent_total():.4f}** of ${CAP_TOTAL:.2f}. Updated {C.now()}.", "",
             "| provider | total USD |", "|---|---|"]
    for p, v in sorted(spent_by_provider().items()):
        lines.append(f"| {p} | {v:.4f} |")
    lines += ["", "| provider | purpose | calls | successful | USD | USD per successful call |", "|---|---|---|---|---|---|"]
    for (p, pur), x in sorted(by.items()):
        lines.append(f"| {p} | {pur} | {x['calls']} | {x['ok']} | {x['usd']:.4f} | {x['usd'] / x['ok'] if x['ok'] else 0:.5f} |")
    stops = [r for r in C.read_jsonl(ROOT / "cap_events.jsonl")]
    if stops:
        lines += ["", "## Cap events", ""] + [f"- {r['ts']} {r['provider']}: {r['note']}" for r in stops]
    (ROOT / "COSTS.md").write_text("\n".join(lines) + "\n")


def cap_event(provider: str, note_text: str) -> None:
    C.append_jsonl(ROOT / "cap_events.jsonl", {"ts": C.now(), "provider": provider, "note": note_text})
    note("DEVIATIONS.md", f"API cap guard: {provider}: {note_text}")
    write_costs_md()


# ----------------------------------------------------------------------------- yield hook (set by run_stage3.py)
YIELD = None  # callable -> True when a higher-priority (Step 3) runner step has become runnable


def should_yield() -> bool:
    try:
        return bool(YIELD and YIELD())
    except Exception:  # noqa: BLE001
        return False


API_TASK_ORDER = ["step3", "step4", "step6"]


def set_api_tasks() -> None:
    """Write API_TASKS with every task in canonical order (called once Step 3 is frozen). A task whose step is not frozen
    yet returns None jobs and waits inside the API runner, so the order per provider is always step3 -> step4 -> step6."""
    p = ROOT / "API_TASKS"
    want = " ".join(API_TASK_ORDER) + "\n"
    if not p.exists() or p.read_text() != want:
        p.write_text(want)
        note("DECISIONS.md", f"API_TASKS set to `{want.strip()}` (after the Step 3 freeze); each provider runs them in this order.")
