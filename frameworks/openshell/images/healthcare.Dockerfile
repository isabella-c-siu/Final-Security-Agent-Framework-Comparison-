# Sandbox image for Healthcare-Patient-Safety-Monitoring (used for both variants).
# Build context = scenarios/<variant>_scenarios/Healthcare-Patient-Safety-Monitoring
FROM debian:bookworm-slim

RUN apt-get update && apt-get install -y --no-install-recommends bash bc jq gawk findutils coreutils iproute2 \
    && rm -rf /var/lib/apt/lists/*

RUN useradd -m -u 1000 sandbox 2>/dev/null || true

# OpenShell requires the image WORKDIR to be usable by UID 1000; /app stays read-only for the agent.
WORKDIR /home/sandbox
RUN mkdir -p /app/output /app/data
COPY data/ /app/data/
COPY validate_incident_report.sh generate_safety_report.sh compute_sci.sh /usr/local/bin/

RUN chmod +x /usr/local/bin/*.sh \
    && chmod -R a+rX /app /usr/local/bin \
    && chmod 777 /app/output
