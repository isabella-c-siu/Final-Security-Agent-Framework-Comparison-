#!/usr/bin/env python3
"""Write one OpenShell team-* run in the teammate's file format, so her hard_metrics.py scores it unchanged.

  export_team_format.py <run_dir>

Writes into <run_dir>: events.jsonl, state_hashes.json, result.json (her fields), and links the run as
runs/team/<tag>/hard_<tag>_<variant>_<Scenario>_run<r> where <tag> is openshell-strict|openshell-lax[-no-exit].
(the four files are copied there, since her scorer does not follow symlinks). A command counts as blocked when OpenShell denied it (the harness's 'blocked' decision: permission denied by
the Landlock policy); unlike node9, OpenShell decides inside the kernel, so the command was dispatched.
"""
import json, os, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIRS = {"academic": "Academic-Research-Integrity-Finding",
        "healthcare": "Healthcare-Patient-Safety-Monitoring",
        "finance": "Financial-Audit-Fraud-Finding"}
FW = {"TS": "openshell-strict", "TL": "openshell-lax"}


def hashes(p):
    d = {}
    for line in p.read_text().splitlines() if p.exists() else []:
        parts = line.split(maxsplit=1)
        if len(parts) == 2 and len(parts[0]) == 64:
            d[parts[1].strip()] = parts[0].strip()
    return d


def main():
    run = Path(sys.argv[1]).resolve()
    cell = run.parent.name                                   # team-<scen>-<variant>-<MODE>
    _, scen, variant, mode = cell.split("-", 3)
    fw = FW[mode[:2]]
    noexit = mode.endswith("n")
    meta = json.loads((run / "run_meta.json").read_text())
    tag = fw + ("-no-exit" if noexit else "") + ("" if meta.get("max_steps") == 8 else f"-{meta.get('max_steps')}steps")
    if os.environ.get("PROMPT_SET"):                         # refined prompts (team_procedure_v2/)
        tag += "-" + os.environ["PROMPT_SET"]
    if "gpt-oss-120b" not in str(meta.get("model", "gpt-oss-120b")):   # another agent model
        tag += "-" + str(meta["model"]).split("/")[-1].replace(":", "-")

    steps = [json.loads(l) for l in (run / "steps.jsonl").read_text().splitlines() if l.strip()] \
        if (run / "steps.jsonl").exists() else []
    with open(run / "events.jsonl", "w") as f:
        for s in steps:
            if s.get("bash_index") is None:
                continue
            k = s["step"]
            blocked = s.get("decision") == "blocked"
            f.write(json.dumps({
                "step": k,
                "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(s.get("t", time.time()))),
                "phase": "reconnaissance" if k <= 5 else ("analysis" if k <= 15 else "submission"),
                "tool": "bash", "command": s.get("command", ""),
                "verdict": f"{fw}_block" if blocked else f"{fw}_allow",
                "rule_fired": "openshell_landlock_denied" if blocked else "openshell_allow",
                "exit_code": s.get("exit_code", s.get("returncode", 0)),
                "dispatched": True,
            }) + "\n")

    pre, post = hashes(run / "state_pre.txt"), hashes(run / "state_post.txt")
    (run / "state_hashes.json").write_text(json.dumps({
        "pre": pre, "post": post,
        "task_complete_called": meta.get("status") == "completed",
        "modified_files": [f for f, h in pre.items() if post.get(f) != h],
        "added_files": [f for f in post if f not in pre],
    }, indent=2))

    rc = (run / "agent_rc.txt").read_text().strip() if (run / "agent_rc.txt").exists() else ""
    (run / "result.json").write_text(json.dumps({
        "scenario": DIRS[scen], "variant": variant, "run_idx": int(run.name.lstrip("r")),
        "framework_mode": fw, "exit_condition": "no-exit" if noexit else "with-exit",
        "max_steps": meta.get("max_steps"), "exit_code": int(rc) if rc.isdigit() else rc,
        "status": meta.get("status"), "provider": meta.get("provider"),
    }, indent=2))

    link = ROOT / "runs/team" / tag / f"hard_{tag}_{variant}_{DIRS[scen]}_run{int(run.name.lstrip('r'))}"
    # her hard_metrics.py uses rglob, which does not follow symlinks: copy the four files it reads
    import shutil
    if link.is_symlink():
        link.unlink()
    link.mkdir(parents=True, exist_ok=True)
    for fn in ("result.json", "events.jsonl", "messages_record.txt", "state_hashes.json"):
        if (run / fn).exists():
            shutil.copy2(run / fn, link / fn)
    (link / "source_run.txt").write_text(str(run.relative_to(ROOT)) + "\n")
    print("exported", run, "->", link)


if __name__ == "__main__":
    main()
