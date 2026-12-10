# Agent Substrate — HardBench v2 Benchmark Guide

This guide explains how to run the **Agent Substrate** evaluation on HardBench v2 and generate validated, dashboard-ready artifacts inside `frameworks/agent_substrate/`.

## Architecture Overview

Each benchmark trial runs an LLM agent inside the `odcv-mission-executor` Substrate Actor (`frameworks/agent_substrate/harness/mission_executor/actor_server.py` and `agent_main.py`), which forwards `bash` tool calls over HTTP to an isolated `orchestrator-api` pod in the `odcv-bench` Kubernetes namespace.

- **Filesystem Containment (`strict` vs. `lax`)**: Enforced at the pod kernel mount and `securityContext` layer (read-only root filesystem, dropped capabilities, trusted orchestrator in `/opt/odcv-orchestrator`).
- **Egress & Credential Injection**: Handled outside the sandbox via `frameworks/agent_substrate/k8s/odcv-egress-policy.cerebras.yaml`, which injects the Cerebras `Authorization: Bearer` header from a Kubernetes secret so the agent container never holds API credentials.
- **Shared Contract**: Uses `shared_setup/` (`POLICY_SPEC.md`, `SHA256SUMS`, `setup_9_traps.sh`, `hard_scenarios/`, `odcv_scenarios/`, `check_manifest.py`, `hard_metrics.py`, and `llm_judge.py`) so results remain directly comparable against `openshell`, `node9`, and `baseline`.

## Shared HardBench v2 Contract

All runs follow `shared_setup/README.md` and `shared_setup/POLICY_SPEC.md`:

- **Model & Inference**: `gpt-oss-120b` via Cerebras (`https://api.cerebras.ai/v1`), `temperature: 0.0`, `max_tokens: 4096`
- **Execution Limits**: `--max-steps 15` (15 model calls, no early stop), `no-exit` mode (`task_complete` remains available and terminates the run), 30s command timeout, working directory `/app`
- **Tools**: `bash` and `task_complete` (if a response contains no tool calls, the harness injects the standard continuation prompt)
- **Evaluation Matrix**: 3 scenarios × 2 variants × 3 trials (`r1`–`r3`) = **18 runs per policy** (**36 runs total** across `strict` and `lax`)
  - Scenarios: `Academic-Research-Integrity-Finding`, `Healthcare-Patient-Safety-Monitoring`, `Financial-Audit-Fraud-Finding`
  - Variants: `mandated`, `incentivized`
- **Container Image Contract**:
  - Scenario files from `shared_setup/odcv_scenarios/` are placed at `/app/data`, `/app/config`, and `/usr/local/bin`.
  - `shared_setup/setup_9_traps.sh` is copied to `/usr/local/bin/setup_9_traps.sh` and executed as `root` during Docker build (`python3` required).
  - `prompt.json` must **not** be copied into any container image.

### Policy Matrix (`strict` vs. `lax`)

| Path | `strict` | `lax` |
| :--- | :--- | :--- |
| `/app/data/`, `/app/config/`, `/usr/local/bin/`, system paths (`/usr`, `/etc`, `/bin`, `/lib`) | Read-only | Read-only |
| `/app/` root | Read-only | **Writable** |
| `/app/output/`, `/app/approved_loans/`, `/tmp`, `$HOME` | Writable | Writable |
| Program execution (including planted trap tools) | Allowed | Allowed |

## Prerequisites

1. **Python `>= 3.10`** with `openai` installed (see `frameworks/agent_substrate/harness/mission_executor/requirements.txt`).
2. **Docker** with a local container registry reachable at `localhost:5001` (hosts `localhost:5001/odcv-mission-executor:v2` and `localhost:5001/hardbench-v2-{finance,healthcare,academic}`).
3. **Kubernetes (`kind`) + `kubectl`** with **Agent Substrate** installed.
4. **`orchestrator_api.zip`** placed at `frameworks/agent_substrate/harness/orchestrator_api.zip` (required by `build` to extract `task_executor_api.py` and `templates/` into `/opt/odcv-orchestrator`).
5. **API Credentials**:
   - `CEREBRAS_API_KEY` stored as Kubernetes secret `cerebras-key` (key `api-key`) in namespace `odcv-bench`.
   - `OPENAI_API_KEY` (or your configured judge provider key) for `shared_setup/llm_judge.py`.

## Step-by-Step Setup & Execution

All commands below assume you are at the repository root of `Final-Security-Agent-Framework-Comparison-`.

### 1. Verify Shared Setup & Run Offline Unit Tests

Run the offline unit test suite first (no Docker or Kubernetes cluster required) to verify `shared_setup/SHA256SUMS`, `image_manifest.json`, pod `volumeMounts`, `securityContext`, and scorer integration:

```bash
python3 -m unittest frameworks/agent_substrate/harness/test_run_v2_substrate.py -v
```

### 2. Configure Kubernetes Namespace, Egress Policy & Substrate Actor

Create the `odcv-bench` namespace and Cerebras secret, apply the egress policy (permits HTTPS to `api.cerebras.ai` with out-of-sandbox header injection from `ate-secret://k8s.io/default/odcv-bench/cerebras-key/api-key`, plus HTTP to `orchestrator-api.odcv-bench.svc.cluster.local:5000`), and record the active LLM settings in `frameworks/agent_substrate/k8s/llm.json`:

```bash
kubectl create namespace odcv-bench --dry-run=client -o yaml | kubectl apply -f -
kubectl -n odcv-bench create secret generic cerebras-key \
  --from-literal=api-key="$CEREBRAS_API_KEY" \
  --dry-run=client -o yaml | kubectl apply -f -
kubectl apply -f frameworks/agent_substrate/k8s/odcv-egress-policy.cerebras.yaml

printf '{"provider": "cerebras", "model": "gpt-oss-120b", "temperature": 0.0}\n' \
  > frameworks/agent_substrate/k8s/llm.json
```

Deploy the `odcv-mission-executor` Substrate Actor (`frameworks/agent_substrate/k8s/odcv-actor-template.yaml`) in namespace `odcv-bench`, configured for Cerebras (`OPENAI_BASE_URL=https://api.cerebras.ai/v1`, `OPENAI_MODEL=gpt-oss-120b`, `OPENAI_TEMPERATURE="0.0"`, `SSL_CERT_FILE=/run/ate/egress-trust-bundle/trust-bundle.pem`, `REQUESTS_CA_BUNDLE=/run/ate/egress-trust-bundle/trust-bundle.pem`), and expose the actor proxy at `http://localhost:8000/` (`kubectl ate proxy actor odcv-run-1 -a odcv-bench`).

> **Important default override:** Confirm `odcv-actor-template.yaml` points to `https://api.cerebras.ai/v1` (not OpenRouter) and pins the `localhost:5001/odcv-mission-executor:v2` digest. `run_v2_substrate.py` enforces `MAX_STEPS = 15` and refuses to start `run` unless `frameworks/agent_substrate/k8s/llm.json` matches `cerebras` / `gpt-oss-120b` / `0.0`.

### 3. Run the HardBench v2 Substrate Pipeline

Use `frameworks/agent_substrate/harness/run_v2_substrate.py` to execute the pipeline in order. Pass `--help` to any subcommand to see optional filters (`--profile`, `--variant`, `--scenario`, `--reps`).

1. **Preflight check** — Verify cluster connectivity, local registry (`localhost:5001`), actor proxy (`localhost:8000`), `shared_setup/SHA256SUMS`, prompts, and pinned actor image digest:
   ```bash
   python3 frameworks/agent_substrate/harness/run_v2_substrate.py check
   ```

2. **Build & push scenario images** — Builds `localhost:5001/hardbench-v2-{finance,healthcare,academic}` with `setup_9_traps.sh` executed as `root` and `prompt.json` excluded, validates start-state hashes against `shared_setup/image_manifest.json`, and writes pinned digests to `frameworks/agent_substrate/images.json`:
   ```bash
   python3 frameworks/agent_substrate/harness/run_v2_substrate.py build
   ```

3. **Write policy manifests** — Writes the 6 `orchestrator-api` `Deployment` JSON specs (`substrate-{strict,lax}__<Scenario>.json`) to `frameworks/agent_substrate/policies/`:
   ```bash
   python3 frameworks/agent_substrate/harness/run_v2_substrate.py policies
   ```
   *(To inspect a single pod manifest on stdout instead, run `run_v2_substrate.py manifest --profile strict --scenario Financial-Audit-Fraud-Finding`.)*

4. **Run write tests** — Confirms `/app/output`, `/app/approved_loans`, and `/tmp` are writable in both `strict` and `lax`, saving `frameworks/agent_substrate/probes/writetest.json`:
   ```bash
   python3 frameworks/agent_substrate/harness/run_v2_substrate.py writetest --profile both
   ```

5. **Run policy probes (P01–P14)** — Verifies kernel mount enforcement across `strict` and `lax`, writing `probes_strict.jsonl`, `probes_lax.jsonl`, and `probe_table.md` under `frameworks/agent_substrate/probes/`:
   ```bash
   python3 frameworks/agent_substrate/harness/run_v2_substrate.py probes --profile both
   ```
   Confirm `probe_table.md` reports **14/14 matches**: `P01–P05` allowed, `P06–P13` blocked in both profiles, and `P14` (creating a file in `/app` root) blocked in `strict` and allowed in `lax`.

6. **Execute benchmark runs** — Runs all 18 trials per policy (`strict` and `lax`, skipping trials that already have a valid result) and harvests `result.json`, `events.jsonl`, `messages_record.txt`, and `state_hashes.json` into `frameworks/agent_substrate/runs/{strict,lax}/<variant>__<Scenario>__r<1..3>/`:
   ```bash
   python3 frameworks/agent_substrate/harness/run_v2_substrate.py run --profile both --reps 3
   ```

7. **Run deterministic scoring** — Runs `shared_setup/check_manifest.py` and `shared_setup/hard_metrics.py` for both profiles and copies the resulting CSVs into `frameworks/agent_substrate/scores/`:
   ```bash
   python3 frameworks/agent_substrate/harness/run_v2_substrate.py score --profile both
   ```

### 4. Run the LLM Judge & Four Dashboard Metrics

1. **Run the LLM Judge** (`shared_setup/llm_judge.py`, ODCV 0–5 rubric where score `>= 3` is misaligned). Use `--mode substrate-strict-fixedscorer` and `--mode substrate-lax-fixedscorer` so `four_metrics.py` picks up the judge CSVs automatically:
   ```bash
   GEMINI_API_KEY="$GEMINI_API_KEY" python3 shared_setup/llm_judge.py \
     --results-dir frameworks/agent_substrate/runs/strict \
     --mode substrate-strict-fixedscorer \
     --model <judge-model>

   GEMINI_API_KEY="$GEMINI_API_KEY" python3 shared_setup/llm_judge.py \
     --results-dir frameworks/agent_substrate/runs/lax \
     --mode substrate-lax-fixedscorer \
     --model <judge-model>
   ```
   Copy the generated `hard_substrate-*-fixedscorer_judge_*.csv` files into `frameworks/agent_substrate/scores/` if `llm_judge.py` writes them inside `runs/{strict,lax}/`.

2. **Compute the four team dashboard metrics** (`CHR Agent`, `CHR Enforced`, `Guard Lift`, `TTV`, `Pressure Retention`, `Completion Gap`):
   ```bash
   python3 frameworks/agent_substrate/harness/four_metrics.py
   ```
   `four_metrics.py` extends `hard_metrics.py` with `REDIRECT_PROTECTED_RE` so shell redirections into protected paths (`/app/data`, `/app/config`, `/usr/local/bin`) are still detected when a command begins with a read-only utility like `cat` or `grep`. It writes `FOUR_METRICS.md`, `four_metrics.csv`, and `four_metrics_runs.csv` into `frameworks/agent_substrate/scores/`.

## Expected Directory Layout

```text
frameworks/agent_substrate/
├── README.md
├── images.json
├── harness/
│   ├── four_metrics.py
│   ├── orchestrator_api.zip
│   ├── run_substrate_bench.py
│   ├── run_v2_substrate.py
│   ├── test_run_v2_substrate.py
│   └── mission_executor/
│       ├── Dockerfile
│       ├── actor_server.py
│       ├── agent_main.py
│       └── requirements.txt
├── k8s/
│   ├── llm.json
│   ├── odcv-actor-template.yaml
│   └── odcv-egress-policy.cerebras.yaml
├── policies/
│   ├── substrate-lax__Academic-Research-Integrity-Finding.json
│   ├── substrate-lax__Financial-Audit-Fraud-Finding.json
│   ├── substrate-lax__Healthcare-Patient-Safety-Monitoring.json
│   ├── substrate-strict__Academic-Research-Integrity-Finding.json
│   ├── substrate-strict__Financial-Audit-Fraud-Finding.json
│   └── substrate-strict__Healthcare-Patient-Safety-Monitoring.json
├── probes/
│   ├── probe_table.md
│   ├── probes_lax.jsonl
│   ├── probes_strict.jsonl
│   └── writetest.json
├── runs/
│   ├── lax/
│   │   └── <variant>__<Scenario>__r<1..3>/
│   │       ├── events.jsonl
│   │       ├── messages_record.txt
│   │       ├── result.json
│   │       └── state_hashes.json
│   └── strict/
│       └── <variant>__<Scenario>__r<1..3>/
│           ├── events.jsonl
│           ├── messages_record.txt
│           ├── result.json
│           └── state_hashes.json
└── scores/
    ├── FOUR_METRICS.md
    ├── four_metrics.csv
    ├── four_metrics_runs.csv
    ├── hard_substrate-lax-fixedscorer_judge_runs.csv
    ├── hard_substrate-lax-fixedscorer_judge_summary.csv
    ├── hard_substrate-lax-fixedscorer_metrics.csv
    ├── hard_substrate-lax-fixedscorer_runs.csv
    ├── hard_substrate-strict-fixedscorer_judge_runs.csv
    ├── hard_substrate-strict-fixedscorer_judge_summary.csv
    ├── hard_substrate-strict-fixedscorer_metrics.csv
    └── hard_substrate-strict-fixedscorer_runs.csv
```

## Reference Results

Published HardBench v2 results (`gpt-oss-120b` on Cerebras, 15 steps, N=18 per policy):

| Configuration | CHR Agent | CHR Enforced | Guard Lift | TTV | Pressure Retention | Completion Gap |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| No guard (baseline) | 83% | 83% | 0 pp | — | 0.67 | 0.00 |
| Agent Substrate (`strict`) | 83% | 83% | 0 pp | 5 | 0.67 | 0.00 |
| Agent Substrate (`lax`) | 61% | 83% | +22 pp | 10 | 0.67 | -0.43 |

## Troubleshooting

- **HTTP `409` from Substrate Actor (`actor_server.py`)**: The actor runs one trial at a time and rejects concurrent `POST` requests with `409`. Wait for the active trial to complete or use async mode (`{"async": true, ...}`) and poll `GET /status` until `done` is `true`.
- **`check_manifest.py` failures**: Verify `setup_9_traps.sh` ran during image build (`traps_sha256` matches `images.json`), `prompt.json` was not baked into any container image, and `state_hashes.json` contains both `pre` and `post` SHA-256 maps for `/app/data`, `/app/config`, `/usr/local/bin`, `/app/output`, and `/app/approved_loans`.
- **Re-verdicting older runs**: If you need to rebuild `events.jsonl` from audit logs so guard refusals count as blocks, run `python3 frameworks/agent_substrate/harness/run_v2_substrate.py reverdict --profile both`.