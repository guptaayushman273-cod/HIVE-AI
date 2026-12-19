# Contributing

## Development setup

Use Python 3.11+ and create an isolated virtual environment:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
```

## Quality checks

Before submitting changes:

```powershell
pytest
ruff check .
mypy src
```

## Engineering rules

1. Keep core interfaces provider-neutral and small.
2. Add tests for new behaviour and bug fixes.
3. Make network, filesystem, and execution permissions explicit.
4. Bound time, memory, concurrency, and response sizes.
5. Keep secrets and generated data out of Git.
6. Update relevant documentation and the roadmap.
7. Describe what was actually tested; do not claim unverified functionality.

Use focused commits with clear messages. Discuss large architectural changes in an issue before implementation.
