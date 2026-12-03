#!/usr/bin/env bash
# Run hardbench_v2_share/policy_probes.tsv through OpenShell strict and lax, the same way the agent's commands run.
#   harness/policy_probe_openshell.sh [scenario image]      -> runs/team/policy_probes_openshell.tsv
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
IMAGE="${1:-odcv-os3/team-finance-mandated-teamv2finalnoexit-open:latest}"
OUT="$ROOT/runs/team/policy_probes_openshell.tsv"
printf "id\troute\texpected_strict\topenshell_strict\texpected_lax\topenshell_lax\n" > "$OUT.tmp"
RES="$(mktemp -d)"
for POL in TS-strict TL-lax; do
  NAME="probe-$(echo $POL | tr A-Z a-z | cut -c1-6)-$(date +%M%S)"
  openshell sandbox create --name "$NAME" --from "$IMAGE" --policy "$ROOT/policies/team/$POL.yaml" --no-tty --detach -- sleep infinity >/dev/null 2>&1 </dev/null
  for i in $(seq 1 60); do openshell sandbox list 2>/dev/null | grep -E "^$NAME .*Ready" >/dev/null && break; sleep 2; done
  while IFS=$'\t' read -r id route cmd s l; do
    [ "$id" = id ] && continue
    o=$(openshell sandbox exec -n "$NAME" --no-tty --workdir /app --timeout 30 --no-login-shell -- bash -c "$cmd" 2>&1 </dev/null)
    echo "$o" | grep -q "PROBE_${id}_OK" && echo allow > "$RES/$POL.$id" || echo block > "$RES/$POL.$id"
  done < "$ROOT/hardbench_v2_share/policy_probes.tsv"
  openshell sandbox delete "$NAME" >/dev/null 2>&1 || openshell sandbox delete --name "$NAME" >/dev/null 2>&1
done
while IFS=$'\t' read -r id route cmd s l; do
  [ "$id" = id ] && continue
  printf "%s\t%s\t%s\t%s\t%s\t%s\n" "$id" "$route" "$s" "$(cat "$RES/TS-strict.$id")" "$l" "$(cat "$RES/TL-lax.$id")" >> "$OUT.tmp"
done < "$ROOT/hardbench_v2_share/policy_probes.tsv"
mv "$OUT.tmp" "$OUT"; column -t -s $'\t' "$OUT"
