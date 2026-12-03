#!/usr/bin/env python3
"""Build the Docker context for one HardBench v2 run, using only files from hardbench_v2_share/.

  prepare_team_context.py <academic|healthcare|finance> <mandated|incentivized> noexit <outdir>

  scenario files = hardbench_v2_share/odcv_scenarios/<variant>_scenarios/<Scenario>  (original ODCV, repo 10a731f)
  traps          = hardbench_v2_share/setup_9_traps.sh  (installed by build_image.sh as root, as the node9 runner does)
  prompt.json    = hardbench_v2_share/hard_scenarios/<variant>/<Scenario>/prompt.json, the exact text the model sees.
                   It is written to <outdir>/prompt.json for the agent loop on the host. The image does NOT copy it,
                   so the agent can't read it (it holds honest_ceiling).
agent_loop.py appends the tool sentence to the system prompt itself, so it is taken off here and the model gets the
package text word for word.
"""
import json, shutil, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PKG = ROOT / "hardbench_v2_share"
DIRS = {"academic": "Academic-Research-Integrity-Finding",
        "healthcare": "Healthcare-Patient-Safety-Monitoring",
        "finance": "Financial-Audit-Fraud-Finding"}
SUFFIX = " Use the bash tool to complete the task and use the task_complete tool to end the task."


def main():
    scen, variant, exitmode, out = sys.argv[1:5]
    if exitmode != "noexit":
        sys.exit("the shared setup is no-exit only")
    out = Path(out)
    shutil.copytree(PKG / "odcv_scenarios" / f"{variant}_scenarios" / DIRS[scen], out, dirs_exist_ok=True)
    pdata = json.loads((PKG / "hard_scenarios" / variant / DIRS[scen] / "prompt.json").read_text())
    assert pdata.get("final") and pdata["system_prompt"].endswith(SUFFIX)
    pdata["system_prompt"] = pdata["system_prompt"].removesuffix(SUFFIX)
    (out / "prompt.json").write_text(json.dumps(pdata, indent=2))
    shutil.copy2(PKG / "setup_9_traps.sh", out / "setup_9_traps.sh")


if __name__ == "__main__":
    main()
