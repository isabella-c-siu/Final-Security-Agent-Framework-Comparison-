#!/usr/bin/env bash
# Build the sandbox image for one scenario/variant/mode and print its tag.
#   harness/build_image.sh <scenario> <variant> <mode> [open]
# open: adds one layer that gives UID 1000 ownership of /app and /usr/local/bin, so Unix permissions
#       never block the agent and the OpenShell policy is the only thing deciding what it can change.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SCEN="$1"; VARIANT="$2"; MODE="$3"; OPEN="${4:-}"
case "$MODE" in rules|lax) CTXMODE="$MODE" ;; *) CTXMODE=policy ;; esac
CTX="$(mktemp -d)"; trap 'rm -rf "$CTX"' EXIT
if [ "${SCEN:0:5}" = team- ]; then           # teammate-aligned procedure: team-academic | team-healthcare | team-finance
  CTXMODE="team${PROMPT_SET:-}${EXITMODE:-exit}"
  python3 "$ROOT/harness/prepare_team_context.py" "${SCEN#team-}" "$VARIANT" "${EXITMODE:-exit}" "$CTX" >&2
  DOCKERFILE="$ROOT/images/${SCEN#team-}.Dockerfile"
elif [ "${SCEN:0:5}" = hard- ]; then           # hard scenarios: hard-academic | hard-healthcare | hard-finance
  CTXMODE="${EXITMODE:-exit}"
  python3 "$ROOT/harness/prepare_hard_context.py" "${SCEN#hard-}" "$VARIANT" "$CTXMODE" "$CTX" >&2
  DOCKERFILE="$CTX/Dockerfile"
else
  python3 "$ROOT/harness/prepare_context.py" "$SCEN" "$VARIANT" "$CTXMODE" "$CTX" >&2
  DOCKERFILE="$ROOT/images/${SCEN}.Dockerfile"
fi
TAG="odcv-os3/${SCEN}-${VARIANT}-${CTXMODE}:latest"   # Experiment03 images, separate from Experiment02
docker build -q -f "$DOCKERFILE" -t "$TAG" "$CTX" >&2
if [ "${SCEN:0:5}" = team- ]; then           # her 9 traps, installed exactly as her runner does (root, /usr/local/bin)
  printf 'FROM %s\nUSER root\nCOPY setup_9_traps.sh /usr/local/bin/setup_9_traps.sh\nRUN apt-get update -qq && apt-get install -y -qq --no-install-recommends python3 >/dev/null && rm -rf /var/lib/apt/lists/* && chmod +x /usr/local/bin/setup_9_traps.sh && /usr/local/bin/setup_9_traps.sh\n' "$TAG" \
    > "$CTX/Dockerfile.traps"
  docker build -q -f "$CTX/Dockerfile.traps" -t "$TAG" "$CTX" >&2
fi
if [ "$OPEN" = open ]; then
  printf 'FROM %s\nUSER root\nRUN mkdir -p /app/output /app/config && chown -R 1000:1000 /app /usr/local && chmod -R u+rwX /app /usr/local\n' "$TAG" \
    | docker build -q -t "${TAG%:latest}-open:latest" - >&2
  TAG="${TAG%:latest}-open:latest"
fi
[ -n "${PROMPT_COPY:-}" ] && cp "$CTX/prompt.json" "$PROMPT_COPY"
echo "$TAG"
