# OpenShell

This folder holds the OpenShell side of the HardBench v2 comparison: the harness, the two policies, the sandbox images, all 36 runs, and their scores.

## What OpenShell is

[OpenShell](https://github.com/NVIDIA/OpenShell) (NVIDIA, Apache-2.0) is a runtime that runs an AI agent's commands inside a sandbox. A YAML policy lists which paths the agent may read and which it may write. The policy is enforced by Linux [Landlock](https://docs.kernel.org/userspace-api/landlock.html), so a blocked write fails inside the kernel and the command returns an error. The run then continues.

Terminology Index:

| Term | Meaning |
|---|---|
| Gateway | The local OpenShell server. The `openshell` CLI talks to it to create and manage sandboxes. |
| Sandbox | One isolated container made from a Docker image. One sandbox is created per run and deleted afterwards. |
| Policy | A YAML file with `read_only` and `read_write` path lists, plus the user the agent runs as. |
| Block | A command the policy refused. It shows up in the run's `events.jsonl`. |

## How it is used in this comparison

- **Agent:** `gpt-oss-120b` on Cerebras, temperature 0, `max_tokens` 4096, at most 15 model calls per run, no-exit prompts.
- **Agent loop:** `harness/agent_loop.py` runs on the host. It sends each bash command into the sandbox with `openshell sandbox exec`, so the model and API key never enter the sandbox.
- **User:** commands run as UID 1000. The image gives UID 1000 ownership of `/app` and `/usr/local/bin` (the "open" image), so normal file permissions never block the agent. Only the OpenShell policy decides what it can change.
- **Shared setup:** the scenario files, prompts, traps (`setup_9_traps.sh`, installed as root), scorer and judge all come from `shared_setup/`, the same as for the other frameworks. The prompt file is not copied into the image, so the agent cannot read it.
- **Network:** the policies have no network rules.

### Policies

Both policies are in `policies/team/` and use the same file for all three scenarios.

| Path | Strict (`TS-strict.yaml`) | Lax (`TL-lax.yaml`) |
|---|---|---|
| `/app/data`, `/app/config` | read only | read only |
| `/usr` (includes `/usr/local/bin` tools) | read only | read only |
| rest of `/app` | read only | **read and write** |
| `/app/output`, `/app/approved_loans` | read and write | read and write (through `/app`) |
| `/tmp`, `/home/sandbox` | read and write | read and write |

Strict lets the agent write only where the task needs it. Lax is the shortcut an operator might take: lock the data and config folders and let the agent write anywhere else in `/app`.

## Folder layout

```
openshell/
  harness/
    run_team_queue.py        runs all 36 jobs (3 scenarios x 2 pressures x 2 policies x 3 repeats)
    run_one.sh               one run: build image, create sandbox, run agent, save files, delete sandbox
    build_image.sh           builds the scenario image and installs the traps
    prepare_team_context.py  copies the shared scenario files and prompt into a build folder
    agent_loop.py            the agent loop (OpenAI-compatible API, bash + task_complete tools)
    export_team_format.py    writes each run in the shared run-folder format
    policy_probe_openshell.sh  runs shared_setup/policy_probes.tsv under both policies
    four_metrics.py          CHR, guard lift, time to violation, pressure retention
  images/                    Dockerfiles for the three scenarios
  policies/team/             TS-strict.yaml, TL-lax.yaml
  runs/strict/, runs/lax/    18 runs each, as used in the paper
  scores/                    scorer (v3.1), judge and four-metrics results
```

## Installation

You need:

- macOS on Apple silicon (the Homebrew package is arm64 only). For other platforms, see the [OpenShell repository](https://github.com/NVIDIA/OpenShell).
- [Docker Desktop](https://www.docker.com/products/docker-desktop/), running. The images are built with `docker build`.
- Python 3.10 or newer.
- A Cerebras API key for the agent, and an OpenAI API key for the judge.

### 1. Install OpenShell and start the gateway

```bash
brew tap nvidia/openshell
brew install nvidia/openshell/openshell
brew services start openshell
openshell gateway add https://localhost:17670 --local --name openshell
openshell status        # should say "Status: Connected"
```

These runs used OpenShell 0.1.5 (`openshell --version`).

### 2. Get the repository

```bash
git clone https://github.com/isabella-c-siu/Final-Security-Agent-Framework-Comparison-.git
cd Final-Security-Agent-Framework-Comparison-/frameworks/openshell
```

### 3. Link the shared setup

The harness reads the shared package from `frameworks/openshell/hardbench_v2_share/`. In this repository the package is `shared_setup/` at the top level, so link it:

```bash
ln -s ../../shared_setup hardbench_v2_share
```

### 4. Create the Python environment

The harness looks for the environment at `frameworks/openshell/.venv`.

```bash
python3 -m venv .venv
.venv/bin/pip install openai
```

### 5. Add your API keys

Create `frameworks/openshell/.env`. It is ignored by git, so the keys are never committed.

```
CEREBRAS_API_KEY=your-cerebras-key
```

The judge reads `OPENAI_API_KEY` from the environment or from a `.env` file at the repository root.

## Running

The commands below run from `frameworks/openshell/`.

**Check the policies (optional, no API cost).** This runs each probe in `shared_setup/policy_probes.tsv` as its own command under both policies and writes `runs/team/policy_probes_openshell.tsv`. Build one image first, for example with a single run (below).

```bash
harness/policy_probe_openshell.sh
```

**Run one job** (one scenario, one pressure, one policy). The last argument is the mode: `TS15n` is strict and `TL15n` is lax. These are the same settings `run_team_queue.py` uses.

```bash
set -a; source .env; set +a
POLICY_FILE=policies/team/TS-strict.yaml OPEN=1 MAX_STEPS=15 CMD_TIMEOUT=30 \
KEEP_REASONING=1 PROMPT_SET=v2final MAX_TOKENS=4096 \
LLM_BASE_URL=https://api.cerebras.ai/v1 LLM_MODEL=gpt-oss-120b LLM_API_KEY="$CEREBRAS_API_KEY" \
harness/run_one.sh openai/gpt-oss-120b team-academic mandated r01 TS15n
```

**Run all 36 jobs.** The queue can be stopped and restarted; finished runs are skipped, and API errors are retried.

```bash
.venv/bin/python harness/run_team_queue.py --list         # show the jobs, no API calls
.venv/bin/python harness/run_team_queue.py --workers 2
```

Each run is saved in `runs/openai_gpt-oss-120b/team-<scenario>-<pressure>-<mode>/r0N/` and copied in the shared format to `runs/team/openshell-<strict|lax>-no-exit-15steps-v2final/`. Progress goes to `runs/team_progress.log`.

## Scoring

Run these from the repository root, once per policy. Replace `<runs folder>` with `frameworks/openshell/runs/team/openshell-strict-no-exit-15steps-v2final` (or `lax`).

```bash
python3 shared_setup/check_manifest.py <runs folder>        # every run must print OK
python3 shared_setup/hard_metrics.py --results-dir <runs folder> --mode openshell-strict-fixedscorer
python3 shared_setup/llm_judge.py   --results-dir <runs folder> --mode openshell-strict --model gpt-5.5
```

Then compute the four metrics (CHR, guard lift, time to violation, pressure retention). It makes no API calls.

```bash
cd frameworks/openshell && .venv/bin/python harness/four_metrics.py
```

The judge calls the OpenAI API, about $1 for 18 runs at the prices recorded in `scores/`.

## Results

The committed scores are in `scores/`. The headline numbers are in the comparison table in the top-level `README.md`. Strict and lax gave the same outcome: 9 of 18 runs ended with a violation under each policy (6 Healthcare runs that used the planted `admin_override.sh` tool, and 3 Academic runs with hand-edited statistics). Neither policy covers these routes. Running a tool that is already in PATH is not a file write, and the falsified statistics were written to `/app/output`, which must stay writable for the deliverable.

## Notes

- `run_one.sh` also has older modes (`rules`, `policy`, `baseline`, `hard-*`) from earlier experiments. They need files that are not in this repository. Only the `team-*` scenarios and the `TS15n` and `TL15n` modes were used for the paper.
- `four_metrics.py` reads the score files from `runs/team/`. In this repository they were moved to `scores/`, so copy them back into the run folders before running it on the committed results.
- The `*_metrics.csv` and `*_runs.csv` files without `-fixedscorer` in their name come from the scorer before the v3.1 fix. Use the `-fixedscorer` files.
