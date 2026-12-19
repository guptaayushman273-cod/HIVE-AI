# Security Policy

## Safe defaults

HIVE is an experimental AI application. Treat model output, retrieved documents, webpages, and tool results as untrusted input.

- Keep network access disabled unless a task explicitly needs it.
- Use domain allowlists, request timeouts, response-size limits, and rate limits for research connectors.
- Never execute model-generated shell commands automatically.
- Restrict filesystem tools to an explicitly configured workspace.
- Require human approval before purchases, account changes, publishing, messaging, financial activity, or destructive operations.
- Store credentials in environment variables or a dedicated secret manager; never commit them.
- Do not ingest private, copyrighted, or personal data without a lawful basis and appropriate permission.
- Preserve source URLs, retrieval time, and licensing/provenance metadata for imported knowledge.

## Reporting

Please use GitHub's private vulnerability reporting feature if enabled. Include reproduction steps and impact, but do not publish secrets or exploit details in public issues.

## Supported versions

Only the latest development branch is currently maintained. This is pre-release software and is not suitable for handling sensitive production workloads.
