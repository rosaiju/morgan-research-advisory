# Security and personal-data scan (Stage 3, 2026-11-30)

**Bottom line: no API key, token, password or `.env` content was found anywhere in git history or in the working
tree.** One personal item needs your decision before going public: your university email address appears in 8
tracked files and in their history.

Repo visibility was not changed. Nothing was pushed except the `stage3` branch, to the existing private remote.

## What was scanned

- **Full history:** all 35 commits on every ref after `git fetch origin` (`main`, `origin/main`,
  `origin/docs-readme`, `stage3`), 320 distinct file versions.
- **The working tree** at the time of the scan.
- **Tool 1: gitleaks 8.24.3** (official release binary, archive SHA-256 `9991e0b2…ee29c`), default rules, run as
  `gitleaks git --log-opts=--all` and `gitleaks dir`. Reports: `/data/stage3/security/gitleaks_{history,tree}.json`
  (secrets redacted).
- **Tool 2: `stage3/code/step2_regex_scan.py`.** It checks every blob in history for e-mail addresses, IPv4
  addresses, Anthropic/OpenAI/Google/Hugging Face/GitHub key shapes, private-key headers, `*_KEY=/TOKEN=/SECRET=`
  assignments and `password=`. It also compares every blob against the **actual values** of the 8 keys in the
  lab server's `.env` files (values compared, never printed). Report: `/data/stage3/security/regex_scan.json`.

## Findings

| # | Finding | Where | Verdict |
|---|---|---|---|
| 1 | gitleaks `generic-api-key` (11 hits) | `manifest/items/item_manifest_lock.json`, the same file under `manifest/history/…`, `local/official/official-lock.json` | **False positive.** These are SHA-256 hashes of files whose names contain "key" or "token" (`answer_key_dev.json`, `tokenizer_config.json`). |
| 2 | Live `.env` values | none | **Clean.** None of the 8 key values occurs in any blob in history. |
| 3 | `.env` files committed | none | **Clean.** Only `runner/.env.example` (variable names, empty values) was ever committed. |
| 4 | Key-shaped strings (`sk-ant-`, `sk-`, `AIza`, `hf_`, `ghp_`, private keys) | none | **Clean.** |
| 5 | `*_KEY=` assignments | `runner/.env.example` | **False positive.** An empty `KEY=` followed by the next line's public base URL. |
| 6 | **Personal e-mail `rosai2@morgan.edu`** | `README.md`, `docs/DETAILS.md`, `local/STAGE1_APPROVED.json`, `local/stage2/FORCED_RERUN_POLICY.json`, `local/stage2/MORGAN_HANDOFF.md` (2×), `local/stage2/STAGE2_APPROVED_local-rtx4060.json`, `local/stage2/STAGE2_APPROVED_morgan-gpu.json` | **Your decision.** It is your own address, used as author and approver. It is in history from the earliest Stage 1/2 commits on. |
| 7 | Other e-mails | `mimo@xiaomi.com`, `service@deepseek.com`, `support@moonshot.ai` in copied model cards | Public vendor contacts. Fine. |
| 8 | IP addresses | `127.0.0.1` (localhost), `0.0.0.0` (bind-all in vendor docs), `1.1.1.1` / `8.8.8.8` (network-blocked test in `scoring/test_docker_code.py`), `6.6.87.2` (a WSL kernel version, not an IP) | **Clean.** No lab-server address is in git. |
| 9 | Course materials, model weights, student data | none in history | **Clean.** |
| 10 | Benchmark questions / answer keys | none. Item manifests hold only ids and content hashes; `answer_key_*.json` is ignored | **Clean**, as the README already states. |

## If you want the e-mail out before going public

Removing it from the **current** files only needs a normal commit (for example replacing it with your GitHub
profile link). Removing it from **history** means rewriting history, which I have not done. If you choose to:

1. Make sure nobody else has a clone you care about (rewriting changes every commit hash after the first affected
   commit).
2. `pip install git-filter-repo`
3. In a fresh mirror clone:
   `git clone --mirror https://github.com/rosaiju/morgan-research-advisory.git && cd morgan-research-advisory.git`
4. `printf 'rosai2@morgan.edu==>REDACTED_EMAIL\n' > ../replace.txt && git filter-repo --replace-text ../replace.txt`
5. Check: `git log --all -p | grep -c rosai2` should print 0.
6. `git push --force --mirror` (this rewrites `main`, `docs-readme` and `stage3` on GitHub).
7. Everyone with a clone must re-clone.

The commit **author** field (`Rohan Sainju <rosaiju@users.noreply.github.com>`) is already a GitHub noreply
address and needs no change.

## Other things to do before making the repo public

- **Stage 2B–2I code is not in git** (`REPRODUCE.md`). Copy it in, then re-run both scans on it.
- **`.gitignore` was extended** (model files, course materials, per-item JSONL, human-check sheets, archives,
  PDFs). `git ls-files -ci --exclude-standard` confirms that no tracked file is newly ignored.
- **A `LICENSE` (MIT) was added for the project's code.** Copied model cards and templates keep their own licenses
  (see the scope note in `LICENSE`).
- **Re-run the scan** after any later commit:
  `/data/stage3/tools/gitleaks/gitleaks git . --log-opts=--all --redact` and
  `python3 -I stage3/code/step2_regex_scan.py . out.json`.
