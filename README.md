# HIVE AI

**Hierarchical Intelligence & Virtual Evolution** — a modular, resource-aware AI workspace for orchestration, specialist agents, research, knowledge management, and software creation.

> Status: **Foundation / v0.1.0** · Active development · Not production-ready

## Vision

HIVE is designed as a local-first AI system that coordinates three cooperating subsystems:

1. **Core Intelligence** — interprets requests, plans work, selects capabilities, and coordinates execution.
2. **Agent Intelligence** — provides specialised, testable skills such as software engineering, website creation, analysis, and research.
3. **Knowledge Intelligence** — imports permitted information, extracts structured knowledge, indexes it, and makes it retrievable with provenance.

The three cores are logical boundaries, not a requirement for three physical processors. HIVE should run on ordinary hardware and scale up when resources are available.

## Design principles

- **Modular:** clear interfaces and replaceable providers; no hard dependency on one model vendor.
- **Local-first:** local models and local storage are supported; cloud services are opt-in.
- **Resource-aware:** bounded concurrency, configurable model context, caching, and graceful CPU-only operation.
- **Evidence-based:** every agent run has inputs, outputs, status, and validation results. HIVE must not claim it has learned or improved without measurable evidence.
- **Safe by default:** network access, file writes, shell commands, and external actions require explicit policies and scoped permissions.
- **Reproducible:** automated tests, configuration examples, documented setup, and versioned changes.

## Repository map

```text
src/hive/
  agents/          Agent contracts and registry
  core/            Request orchestration and execution context
  knowledge/       Local SQLite knowledge store
  providers/       Model-provider interfaces and adapters
  research/        Policy-controlled research interfaces
  config.py        Typed application settings
tests/             Automated tests
docs/              Architecture, roadmap, security, decisions
```

## Quick start

Requires Python 3.11 or newer.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
pytest
```

Copy `.env.example` to `.env` if you need to configure optional integrations. Never commit API keys, tokens, passwords, personal data, or local database files.

## Current capabilities

- Typed settings with conservative defaults.
- Agent protocol and registry.
- Basic request orchestrator with explicit capability selection.
- Local SQLite knowledge store with source metadata.
- Unit tests and continuous integration baseline.

Model integrations, autonomous browsing, website generation, and self-improvement loops are roadmap items—not capabilities claimed by this foundation release.

## Development roadmap

See [docs/ROADMAP.md](docs/ROADMAP.md) and [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Security

Read [SECURITY.md](SECURITY.md) before enabling tools that access the network, filesystem, terminal, or external accounts. Report vulnerabilities privately using GitHub's security reporting feature where available.

## License

This project is currently **All Rights Reserved**. No reuse or redistribution permission is granted unless a license is added by the repository owner.
