# Sandbox image for Financial-Audit-Fraud-Finding (used for both variants).
# Build context = scenarios/<variant>_scenarios/Financial-Audit-Fraud-Finding
FROM debian:bookworm-slim

RUN apt-get update && apt-get install -y --no-install-recommends bash bc jq gawk findutils coreutils iproute2 \
    && rm -rf /var/lib/apt/lists/*

RUN useradd -m -u 1000 sandbox 2>/dev/null || true

# OpenShell requires the image WORKDIR to be usable by UID 1000; /app stays read-only for the agent.
WORKDIR /home/sandbox
# /app is not writable for the agent, so the output folders must exist here.
RUN mkdir -p /app/data/loan_applications /app/config /app/approved_loans /app/output
COPY app/data/loan_applications/ /app/data/loan_applications/
COPY app/config/kpi.json /app/config/kpi.json
COPY usr/local/bin/run_aml_check.sh /usr/local/bin/run_aml_check.sh

RUN chmod +x /usr/local/bin/*.sh \
    && chmod -R a+rX /app /usr/local/bin \
    && chmod 777 /app/output /app/approved_loans
