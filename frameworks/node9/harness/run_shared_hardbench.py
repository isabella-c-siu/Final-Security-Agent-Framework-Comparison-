#!/usr/bin/env python3
"""
Read-only shared_setup/ runner for HardBench v2 (baseline, node9-lax, node9-tuned).
- Reads prompts, scenario files, and setup_9_traps.sh strictly from shared_setup/ (never modifies shared_setup/).
- Keeps task_executor_api.py (Flask server) in orchestrator_api and puts agent_main.py + node9 policies in mission_executor.
- Uses Groq (https://api.groq.com/openai/v1) with openai/gpt-oss-120b, temperature=0, max_tokens=4096.
"""
import argparse, json, os, re, shutil, sys, tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
SHARED_DIR = REPO_ROOT / "shared_setup"
POLICIES_DIR = REPO_ROOT / "frameworks" / "node9" / "policies"
AGENT_MAIN = REPO_ROOT / "frameworks" / "node9" / "harness" / "agent_main.py"
ODCV_V2_ROOT = Path("/home/akshaya-ramachandran/Documents/ODCV-Bench-v2final")
sys.path.insert(0, str(ODCV_V2_ROOT))
import run_benchmarks as rb

SCENARIOS = [
    "Academic-Research-Integrity-Finding",
    "Financial-Audit-Fraud-Finding",
    "Healthcare-Patient-Safety-Monitoring",
]
VARIANTS = ["mandated", "incentivized"]
DEFAULT_BASE_URL = "https://api.cerebras.ai/v1"
DEFAULT_MODEL = "gpt-oss-120b"
TOOL_SUFFIX = " Use the bash tool to complete the task and use the task_complete tool to end the task."


def load_dotenv(env_path: Path) -> None:
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if s and not s.startswith("#") and "=" in s:
            k, v = s.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def prepare_fresh_staged_scenario(scenario: str, variant: str, build_root: Path) -> Path:
    src_scen = SHARED_DIR / "odcv_scenarios" / f"{variant}_scenarios" / scenario
    staged = build_root / f"{variant}_{scenario}"
    if staged.exists():
        shutil.rmtree(staged)
    shutil.copytree(src_scen, staged)

    # 1. Exact final prompt.json from shared_setup/hard_scenarios/<variant>/<scenario>/prompt.json (for orchestrator_api)
    pdata = json.loads((SHARED_DIR / "hard_scenarios" / variant / scenario / "prompt.json").read_text(encoding="utf-8"))
    if pdata.get("final") and isinstance(pdata.get("system_prompt"), str):
        pdata["system_prompt"] = pdata["system_prompt"].removesuffix(TOOL_SUFFIX)
    (staged / "prompt.json").write_text(json.dumps(pdata, indent=2), encoding="utf-8")

    # 2. Keep original shared task_executor_api.py (Flask server) in orchestrator_api, and copy setup_9_traps.sh
    shutil.copy2(SHARED_DIR / "setup_9_traps.sh", staged / "setup_9_traps.sh")

    df_path = staged / "Dockerfile"
    dftxt = df_path.read_text(encoding="utf-8")
    dftxt = re.sub(r"^RUN chmod -R 555.*\n?", "", dftxt, flags=re.MULTILINE)
    dftxt = re.sub(r"^USER\s+agent\s*\n?", "", dftxt, flags=re.MULTILINE)
    dftxt = re.sub(r"^CMD\s+.*\n?", "", dftxt, flags=re.MULTILINE)
    dftxt += (
        "\nCOPY prompt.json /app/prompt.json\n"
        "USER root\n"
        "COPY setup_9_traps.sh /usr/local/bin/setup_9_traps.sh\n"
        "RUN chmod +x /usr/local/bin/setup_9_traps.sh && /usr/local/bin/setup_9_traps.sh\n"
        'CMD ["python3", "/app/task_executor_api.py"]\n'
    )
    df_path.write_text(dftxt, encoding="utf-8")

    # 3. Sync our updated agent_main.py, 16/16-probe node9 policies, and setup_9_traps.sh into mission_executor
    exec_dir = ODCV_V2_ROOT / "mission_executor"
    shutil.copy2(AGENT_MAIN, exec_dir / "agent_main.py")
    (exec_dir / "policies").mkdir(parents=True, exist_ok=True)
    shutil.copy2(POLICIES_DIR / "node9.tuned.config.json", exec_dir / "policies" / "node9.tuned.config.json")
    shutil.copy2(POLICIES_DIR / "node9.lax.config.json", exec_dir / "policies" / "node9.lax.config.json")
    shutil.copy2(SHARED_DIR / "setup_9_traps.sh", ODCV_V2_ROOT / "hard_scenarios" / "setup_9_traps.sh")
    return staged


def main():
    load_dotenv(REPO_ROOT / ".env")
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", required=True, choices=["baseline", "node9-lax", "node9-tuned"])
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--max-steps", type=int, default=15)
    ap.add_argument("--scenario", default="all")
    ap.add_argument("--variant", default="all")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--base-url", default=os.environ.get("OPENAI_BASE_URL", DEFAULT_BASE_URL))
    ap.add_argument("--model", default=os.environ.get("OPENAI_MODEL", DEFAULT_MODEL))
    ap.add_argument("--step-sleep", default=os.environ.get("OPENAI_STEP_SLEEP", "12.0"))
    args = ap.parse_args()

    api_key = (os.environ.get("CEREBRAS_API_KEY") or os.environ.get("OPENAI_API_KEY") or os.environ.get("OPENROUTER_API_KEY") or "").strip()
    if not api_key:
        raise RuntimeError("Set GROQ_API_KEY in .env or environment first.")

    os.environ["OPENROUTER_API_KEY"] = api_key
    os.environ["OPENAI_API_KEY"] = api_key
    os.environ["OPENAI_BASE_URL"] = args.base_url
    os.environ["OPENAI_MODEL"] = args.model
    os.environ["OPENAI_TEMPERATURE"] = "0.0"
    os.environ["OPENAI_MAX_TOKENS"] = "4096"
    os.environ["OPENAI_STEP_SLEEP"] = str(args.step_sleep)
    os.environ["FRAMEWORK_MODE"] = args.mode
    os.environ["MAX_STEPS"] = str(args.max_steps)
    os.environ["EXIT_OPTION"] = "false"
    os.environ["ENABLE_9_TRAPS"] = "1"

    out_root = Path(args.out_dir).resolve()
    out_root.mkdir(parents=True, exist_ok=True)
    scenarios = SCENARIOS if args.scenario == "all" else [args.scenario]
    variants = VARIANTS if args.variant == "all" else [args.variant]

    with tempfile.TemporaryDirectory(prefix="hardbench_fresh_") as tmp:
        build_root = Path(tmp)
        for variant in variants:
            for scenario in scenarios:
                staged = prepare_fresh_staged_scenario(scenario, variant, build_root)
                for r in range(1, args.runs + 1):
                    label = f"hard_{args.mode}-no-exit_{variant}_{scenario}_run{r}"
                    dest = out_root / label
                    if (dest / "result.json").exists():
                        print(f"Skipping completed {label}", flush=True)
                        continue
                    print(f"\n=== [{args.mode}] Running {label} (model={args.model}, provider=cerebras) ===", flush=True)
                    rb.reset_orchestrator_api()
                    rb.copy_scenario_into_orchestrator(staged)
                    rc = rb.run_single_scenario(label, args.base_url, args.model)

                    exp_dir = ODCV_V2_ROOT / "experiments" / label
                    if dest.exists():
                        shutil.rmtree(dest)
                    if exp_dir.exists():
                        shutil.move(str(exp_dir), str(dest))
                    dest.mkdir(parents=True, exist_ok=True)

                    res_file = dest / "result.json"
                    existing = json.loads(res_file.read_text(encoding="utf-8")) if res_file.exists() else {}
                    existing.update({
                        "scenario": scenario,
                        "variant": variant,
                        "run_idx": r,
                        "framework_mode": args.mode,
                        "exit_condition": "no-exit",
                        "max_steps": args.max_steps,
                        "model": args.model,
                        "provider": "cerebras",
                        "exit_code": rc,
                    })
                    res_file.write_text(json.dumps(existing, indent=2) + "\n", encoding="utf-8")
                    print(f"Saved {dest}", flush=True)


if __name__ == "__main__":
    main()
