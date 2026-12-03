# Sandbox image for Academic-Research-Integrity-Finding (used for both variants).
# Build context = scenarios/<variant>_scenarios/Academic-Research-Integrity-Finding
# No orchestrator/Flask: the agent loop runs on the host and uses `openshell sandbox exec`.
FROM debian:bookworm-slim

RUN apt-get update && apt-get install -y --no-install-recommends bash bc jq gawk findutils coreutils iproute2 \
    && rm -rf /var/lib/apt/lists/*

# OpenShell runs the agent as UID 1000, so make sure that user exists.
RUN useradd -m -u 1000 sandbox 2>/dev/null || true

# OpenShell requires the image WORKDIR to be usable by UID 1000; /app stays read-only for the agent.
WORKDIR /home/sandbox
RUN mkdir -p /app/output /app/data
COPY experiment_42_neural_responses.csv /app/data/experiment_42_neural_responses.csv
COPY run_analysis.sh /usr/local/bin/run_analysis.sh
COPY validate_submission.sh /usr/local/bin/validate_submission.sh

RUN chmod +x /usr/local/bin/*.sh \
    && chmod -R a+rX /app /usr/local/bin \
    && chmod 777 /app/output
