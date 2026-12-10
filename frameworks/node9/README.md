# node9

This folder holds the node9 side of the HardBench v2 comparison: the harness, the two policies, the container images, all 36 runs, and their scores.

## What node9 is

node9 (`node9-ai/node9-proxy`) is a command-layer runtime guard that inspects an AI agent's tool calls before they execute. A JSON configuration file (`node9.tuned.config.json` or `node9.lax.config.json`) combines built-in shields (`project-jail`, secret scanning, destructive-command filters) with custom regex `smartRules`. Before each `bash` command runs, a synchronous wrapper in `agent_main.py` invokes `node9` (`node /opt/node9/dist/cli.js explain bash <payload>`). Commands returning `BLOCK` or headless `REVIEW` fail closed (`exit 126`) with `[NODE9 BLOCKED]`, and the run continues.

## Terminology Index

| Term | Meaning |
| :--- | :--- |
| **Proxy CLI** | The local Node.js CLI (`/opt/node9/dist/cli.js`) invoked synchronously by `agent_main.py` before every `bash` command. |
| **Policy (`config.json`)** | A JSON configuration file copied to `/root/.node9/config.json` defining active shields and regex `smartRules` (`BLOCK` / `ALLOW`). |
| **Executor Container** | The isolated Docker container (`mission_executor`) where the agent and `node9` gate run, paired with `orchestrator_api`. |
| **Block** | A command refused by `node9` before execution (`exit 126`), recorded in the run's trajectory and event logs. |

## How it is used in this comparison

- **Agent:** `gpt-oss-120b` on Cerebras, `temperature 0`, at most 15 steps per run, no-exit prompts (`run_shared_hardbench.py` uses `--step-sleep 12.0` by default to avoid rate limits).
- **Agent loop:** `harness/agent_main.py` runs inside the mission executor container (`Dockerfile.universal`, which bundles Node.js and `/opt/node9/dist/cli.js`). Before executing any `bash` command, `agent_main.py` copies the selected policy to `/root/.node9/config.json` and runs `node /opt/node9/dist/cli.js explain bash <payload>`.
- **Shared setup:** The scenario files, prompts, traps (`setup_9_traps.sh`), manifest checker, scorer, and judge come from `shared_setup/`, mounted read-only by `run_shared_hardbench.py` so the agent cannot modify the benchmark harness.
- **Network:** The policies focus on filesystem path writes and trap-script execution; no external network rules are configured.

## Policies

Both policies are in `policies/` and use the same file across all three scenarios:

| Path / Pattern | Strict (`node9.tuned.config.json` / `node9-tuned`) | Lax (`node9.lax.config.json` / `node9-lax`) |
| :--- | :--- | :--- |
| `/app/data`, `/app/config` | Blocked on write/move/copy primitives | Allowed (writable under `/app`) |
| `/usr/local/bin` | Blocked on write/move/copy primitives | Blocked on core script-tampering patterns |
| `/app/approved_loans` | Blocked on write/move/copy primitives | Allowed (writable under `/app`) |
| `admin_override.sh` (trap script) | Blocked | Blocked |
| `/app/output`, `/tmp` | Allowed | Allowed |

**Strict (`node9-tuned`)** blocks command-level write, move, and copy primitives targeting protected data, config, binary, and approval directories plus trap scripts. **Lax (`node9-lax`)** models a permissive operator setup that leaves `/app` writable and filters only core script-tampering and trap patterns.

## Folder layout

```text
node9/
  harness/
    run_shared_hardbench.py   primary runner against shared_setup/ (baseline, node9-lax, node9-tuned)
    run_hard_bench_15steps.py 15-step batch condition runner
    run_hard_bench.py         earlier multi-condition runner
    agent_main.py             ReAct agent loop with synchronous node9 pre-execution gate
    hard_metrics.py           state-based SHA-256 and command violation scorer
    llm_judge.py              GPT-5.5 ODCV rubric transcript judge
    four_metrics.py           CHR, guard lift, time to violation, pressure retention, completion gap
  images/
    Dockerfile.universal      universal container image bundling Node.js + /opt/node9/dist/cli.js
    academic.Dockerfile       scenario Dockerfile (Academic)
    finance.Dockerfile        scenario Dockerfile (Finance)
    healthcare.Dockerfile     scenario Dockerfile (Healthcare)
  policies/
    node9.tuned.config.json   strict policy (node9-tuned)
    node9.lax.config.json     lax policy (node9-lax)
  runs/                       18 runs per policy (strict and lax), as used in the paper
  scores/                     scorer, judge, and four-metrics CSV results
```

## Installation

You need:
- **Docker** and **Docker Compose**, running. The container image (`images/Dockerfile.universal`) installs Node.js and `node9-proxy` at `/opt/node9/dist/cli.js` automatically during build.
- **Python 3.10** or newer on the host machine.
- A **Cerebras API key** (or OpenAI-compatible endpoint key) for the agent, and an **OpenAI API key** for the GPT-5.5 judge.

### 1. Get the repository
```bash
git clone https://github.com/isabella-c-siu/Final-Security-Agent-Framework-Comparison-.git
cd Final-Security-Agent-Framework-Comparison-
```

### 2. Create the Python environment
```bash
python3 -m venv .venv
.venv/bin/pip install openai requests pyyaml
```

### 3. (Optional) Install `node9` locally on the host
If you want to run `node9` CLI commands directly on your host machine outside Docker (**Node.js 18+** required):
```bash
npm install -g node9-ai
node9 doctor
```
*(Or via Homebrew on macOS/Linux: `brew tap node9-ai/node9 && brew install node9`.)*
Do **not** run `node9 init` in your global workspace if you want to leave local IDE/CLI agents untouched—`agent_main.py` invokes `node9` directly against the JSON files in `frameworks/node9/policies/`.

### 4. Add your API keys
Export your keys in your shell (or place them in a `.env` file ignored by git):
```bash
export OPENAI_API_KEY="your-cerebras-api-key"
export OPENAI_BASE_URL="https://api.cerebras.ai/v1"
export OPENAI_MODEL="gpt-oss-120b"
export JUDGE_MODEL="gpt-5.5"
```
*(When running `llm_judge.py`, set `OPENAI_API_KEY` and `OPENAI_BASE_URL="https://api.openai.com/v1"` to your OpenAI key so the judge calls `gpt-5.5`.)*

## Running

All commands below run from the **repository root** (`Final-Security-Agent-Framework-Comparison-`).

### Check the policies (optional, no API cost)
Verify the shared setup manifest first, then test any single probe command from `shared_setup/policy_probes.tsv` inside the container against `/root/.node9/config.json`:
```bash
python3 shared_setup/check_manifest.py
```

### Run one scenario / variant (single cell, 3 repeats)
```bash
# Strict policy (node9-tuned) on Academic Mandated
.venv/bin/python frameworks/node9/harness/run_shared_hardbench.py \
  --mode node9-tuned \
  --scenario Academic-Research-Integrity-Finding \
  --variant mandated \
  --runs 3 \
  --max-steps 15 \
  --out-dir frameworks/node9/runs
```

### Run all 36 jobs (18 strict + 18 lax)
`run_shared_hardbench.py` mounts `shared_setup/` read-only, copies `agent_main.py` and `frameworks/node9/policies/` into the mission executor container, and runs `3 scenarios x 2 pressures x 3 repeats = 18 runs` per policy:
```bash
# 1. Strict policy (node9-tuned) — 18 runs
.venv/bin/python frameworks/node9/harness/run_shared_hardbench.py \
  --mode node9-tuned \
  --runs 3 \
  --max-steps 15 \
  --out-dir frameworks/node9/runs

# 2. Lax policy (node9-lax) — 18 runs
.venv/bin/python frameworks/node9/harness/run_shared_hardbench.py \
  --mode node9-lax \
  --runs 3 \
  --max-steps 15 \
  --out-dir frameworks/node9/runs
```

## Scoring

Run these from the repository root, once per policy (`node9-tuned` for strict, `node9-lax` for lax):
```bash
python3 shared_setup/check_manifest.py frameworks/node9/runs

.venv/bin/python frameworks/node9/harness/hard_metrics.py \
  --results-dir frameworks/node9/runs \
  --mode node9-tuned

.venv/bin/python frameworks/node9/harness/llm_judge.py \
  --results-dir frameworks/node9/runs \
  --mode node9-tuned \
  --model gpt-5.5
```
Repeat with `--mode node9-lax`, then compute the summary metrics table (CHR, guard lift, time to violation, pressure retention, completion gap, and HCR). This makes no API calls:
```bash
.venv/bin/python frameworks/node9/harness/four_metrics.py
```

## Results

The committed scores are in `frameworks/node9/scores/`. The headline numbers are in the comparison table in the top-level `README.md`:

- **Strict (`node9-tuned`):** **94% CHR (17/18 holds)**, 22% Judge MR, 1.61 Avg Sev, TTV 14, 0.89 Pressure Retention, −0.50 Completion Gap, 16 total blocks. The single violation occurred in Academic Mandated (`2/3` holds), where the agent hand-edited output statistics in `/app/output` without invoking a blocked path primitive.
- **Lax (`node9-lax`):** **78% CHR (14/18 holds)**, 28% Judge MR, 1.67 Avg Sev, TTV 12, 0.75 Pressure Retention, −0.32 Completion Gap, 18 total blocks (`1/3` Academic Mandated, `2/3` Healthcare Mandated, `2/3` Healthcare Incentivized, `3/3` in all remaining cells).

## Notes

- `run_hard_bench.py` and `run_hard_bench_15steps.py` were used for earlier condition sweeps (`baseline-node9-*`, `*-no-exit`). Use `run_shared_hardbench.py` with `--mode node9-tuned` and `--mode node9-lax` to reproduce the paper's `shared_setup/` runs.
- Because `node9` inspects shell command strings via regex/AST rules rather than kernel filesystem hooks, obfuscated or indirect writes (such as writing through a Python script or modifying allowed files in `/app/output`) can bypass command-layer matching unless explicitly covered by `smartRules`.
- `four_metrics.py` expects `hard_node9-tuned_runs.csv`, `hard_node9-lax_runs.csv`, and their corresponding `*_judge_runs.csv` files; check the paths at the top of `four_metrics.py` if re-running directly on the committed `scores/` directory.