#!/usr/bin/env python3
"""Experiment03: the shared HardBench v2 setup (hardbench_v2_share/) on OpenShell, strict vs lax policy.

  .venv/bin/python harness/run_team_queue.py [--workers N] [--list]

36 runs = 3 scenarios x 2 variants x {strict, lax} x no-exit x N=3, max 15 model calls each, the shared
team prompts (hardbench_v2_share/hard_scenarios, PROMPT_SET=v2final), task_complete allowed, no early stop.
Modes: TS15n (strict) TL15n (lax); run folders runs/openai_gpt-oss-120b/team-<scen>-<variant>-<mode>/r0N,
exported to runs/team/openshell-<policy>-no-exit-15steps-v2final/.
  strict = policies/team/TS-strict.yaml (G0 + /app readable)   lax = policies/team/TL-lax.yaml (= L1-coarse)
Provider: Cerebras only (CEREBRAS_API_KEY in .env), model gpt-oss-120b (her runs: openai/gpt-oss-120b via OpenRouter;
OpenRouter needs purchased credits, which this account does not have).
Resumable. Progress: runs/team_progress.log
"""
import json, os, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SLUG = "openai_gpt-oss-120b"
LOG = ROOT / "runs/team_progress.log"
POL = {"TS": "TS-strict", "TL": "TL-lax"}
MAX_STEPS = "15"
MODES = ("TS15n", "TL15n")                       # no-exit only (team decision 2026-12-01)
PROMPT_SET = "v2final"                           # hardbench_v2_share/hard_scenarios, used as is
PROVIDER = ("https://api.cerebras.ai/v1", "gpt-oss-120b", "CEREBRAS_API_KEY")


def env_file():
    kv = {}
    for line in (ROOT / ".env").read_text().splitlines():
        if "=" in line and not line.strip().startswith("#"):
            k, v = line.split("=", 1)
            kv[k.strip()] = v.strip()
    return kv


def jobs():
    q = []
    for r in ("r01", "r02", "r03"):            # one full repetition at a time, so partial results stay balanced
        for m in MODES:
            for s in ("academic", "finance", "healthcare"):
                for v in ("mandated", "incentivized"):
                    q.append((f"team-{s}", v, r, m))
    return q


def status(scen, v, r, m):
    p = ROOT / "runs" / SLUG / f"{scen}-{v}-{m}" / r / "run_meta.json"
    return json.loads(p.read_text()).get("status") if p.exists() else None


def log(msg):
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}"
    print(line, flush=True)
    with open(LOG, "a") as f:
        f.write(line + "\n")


def run(job, base, total, idx):
    scen, v, r, m = job
    for attempt in range(3):
        st = status(scen, v, r, m)
        if st and st != "api_error":
            return
        d = ROOT / "runs" / SLUG / f"{scen}-{v}-{m}" / r
        if st == "api_error":
            d.rename(d.with_name(f"{r}-api_error-t{attempt}"))
            time.sleep(120)
        elif d.exists():                         # leftover partial run (no run_meta.json)
            d.rename(d.with_name(f"{r}-partial-{int(time.time())}"))
        env = dict(base, POLICY_FILE=str(ROOT / f"policies/team/{POL[m[:2]]}.yaml"), OPEN="1", MAX_STEPS=MAX_STEPS,
                   CMD_TIMEOUT="30", KEEP_REASONING="1", PROMPT_SET=PROMPT_SET, MAX_TOKENS="4096")   # her executor: 30 s timeout; her loop keeps reasoning
        t0 = time.time()
        subprocess.run([str(ROOT / "harness/run_one.sh"), "openai/gpt-oss-120b", scen, v, r, m], env=env,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        log(f"[{idx}/{total}] {scen} {v} {m} {r}: {status(scen, v, r, m)} ({time.time() - t0:.0f}s)")


def main():
    q = jobs()
    if "--list" in sys.argv:
        for j in q:
            print(*j)
        print(len(q), "jobs"); return
    kv = env_file()
    workers = int(sys.argv[sys.argv.index("--workers") + 1]) if "--workers" in sys.argv else 2
    url, model, key = PROVIDER
    if not kv.get(key):
        sys.exit(f"{key} missing from .env")
    base = {**os.environ, "LLM_BASE_URL": url, "LLM_API_KEY": kv[key], "LLM_MODEL": model,
            "PYTHON": str(ROOT / ".venv/bin/python")}
    log(f"team queue start: {len(q)} jobs on cerebras, {MAX_STEPS} steps, no-exit, prompts {PROMPT_SET}, {workers} workers")
    with ThreadPoolExecutor(workers) as ex:
        for i, j in enumerate(q, 1):
            ex.submit(run, j, base, len(q), i)
    log("team queue finished")


if __name__ == "__main__":
    main()
