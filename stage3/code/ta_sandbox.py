"""Stage 3 Step 4: run a debugging item's tests against a piece of code inside a bubblewrap sandbox
(read-only filesystem, private /tmp, no network, own PID namespace, CPU-time and wall-clock limits).
Docker is not usable by this account (socket permission denied), so bwrap is used instead (logged in DECISIONS.md).
Java uses Temurin JDK 21.0.13.1+2 under /data/stage3/tools/jdk (sha256 bb8a93f9...; only a Java 8 JRE was installed)."""
import os, re, shutil, subprocess, tempfile

JDK = "/data/stage3/tools/jdk/jdk-21.0.13.1+2"
PY = "/usr/bin/python3"
WALL_S = 30

JAVA_MAIN = """public class Main {
    static void check(boolean c) { if (!c) throw new AssertionError("test failed"); }
    public static void main(String[] args) {
%s
        System.out.println("ALL_TESTS_PASSED");
    }
}
"""


def _bwrap(workdir, argv):
    """Same isolation as the Stage 2B sandbox: read-only root, tmpfs over /data /home /tmp /var /run /root (hides .env
    files and keys), no network, own PID/IPC/UTS namespaces, clean environment; the JDK is bound back read-only."""
    cmd = ["bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc",
           "--tmpfs", "/data", "--tmpfs", "/home", "--tmpfs", "/tmp", "--tmpfs", "/var", "--tmpfs", "/run", "--tmpfs", "/root",
           "--ro-bind", JDK, JDK, "--bind", workdir, "/tmp/work", "--chdir", "/tmp/work",
           "--unshare-net", "--unshare-pid", "--unshare-ipc", "--unshare-uts", "--die-with-parent", "--new-session",
           "/usr/bin/prlimit", "--cpu=20", "--as=4000000000", "--nproc=256", "--"] + argv
    env = {"PATH": "/usr/bin:/bin", "HOME": "/tmp/work", "LANG": "C.UTF-8", "PYTHONHASHSEED": "0"}
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=WALL_S, env=env)
        return p.returncode, (p.stdout + p.stderr)[-2000:]
    except subprocess.TimeoutExpired:
        return -9, "TIMEOUT"


def run_tests(item, code):
    """Returns dict(passed: bool, stage, rc, out). `code` is the candidate solution source."""
    d = tempfile.mkdtemp(prefix="ta_sbx_")
    os.chmod(d, 0o777)
    try:
        if item["lang"] == "python":
            with open(os.path.join(d, "t.py"), "w") as f:
                f.write(code + "\n\n# ---- tests ----\n" + item["tests"] + "\nprint('ALL_TESTS_PASSED')\n")
            rc, out = _bwrap(d, [PY, "-I", "t.py"])
            return {"passed": rc == 0 and "ALL_TESTS_PASSED" in out, "stage": "run", "rc": rc, "out": out}
        # java: candidate must define class Solution (non-public is fine; strip a leading `public` if given)
        src = re.sub(r"\bpublic\s+class\s+Solution\b", "class Solution", code)
        body = "\n".join("        " + ln for ln in item["tests"].splitlines())
        with open(os.path.join(d, "Main.java"), "w") as f:
            f.write(src + "\n\n" + JAVA_MAIN % body)
        rc, out = _bwrap(d, [f"{JDK}/bin/javac", "-J-Xmx512m", "-nowarn", "Main.java"])
        if rc != 0:
            return {"passed": False, "stage": "compile", "rc": rc, "out": out}
        rc, out = _bwrap(d, [f"{JDK}/bin/java", "-Xmx256m", "-ea", "-cp", ".", "Main"])
        return {"passed": rc == 0 and "ALL_TESTS_PASSED" in out, "stage": "run", "rc": rc, "out": out}
    finally:
        shutil.rmtree(d, ignore_errors=True)


def extract_code(answer, lang):
    """Take the LAST fenced code block in the model's final answer whose language matches (or is unlabeled)
    and that defines the target. Returns None if none."""
    blocks = re.findall(r"```([A-Za-z0-9_+-]*)[^\n]*\n(.*?)```", answer or "", flags=re.S)
    want = {"python": {"python", "py", "python3", ""}, "java": {"java", ""}}[lang]
    cands = [b for tag, b in blocks if tag.lower() in want]
    return cands


def grade_fix(item, answer):
    """Try code blocks from last to first; pass if any block that defines the function passes the tests."""
    blocks = extract_code(answer, item["lang"])
    key = (r"def\s+%s\s*\(" if item["lang"] == "python" else r"\b%s\s*\(") % re.escape(item["func"])
    tried = [b for b in blocks if re.search(key, b)]
    if not tried:
        return {"graded": False, "passed": False, "reason": "no code block defining " + item["func"]}
    last = None
    for b in reversed(tried):
        code = b
        if item["lang"] == "python" and item.get("prelude") and "class " not in b:
            code = item["prelude"] + "\n\n" + b  # helper classes (Node/TreeNode) if the model omitted them
        if item["lang"] == "java" and "class Solution" not in b:
            code = "class Solution {\n" + b + "\n}"
        r = run_tests(item, code)
        last = r
        if r["passed"]:
            return {"graded": True, "passed": True, "reason": "tests passed", "blocks_tried": len(tried)}
    return {"graded": True, "passed": False, "reason": f"tests failed ({last['stage']} rc={last['rc']})",
            "out": last["out"][-500:], "blocks_tried": len(tried)}
