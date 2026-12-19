# HIVE Development Roadmap

Status labels: **Planned**, **In progress**, **Done**, **Blocked**. A phase is not Done until its acceptance checks pass.

| Phase | Scope | Acceptance criteria | Status |
|---|---|---|---|
| 0 | Repository foundation | Package layout, docs, CI, tests, security baseline | In progress |
| 1 | Core runtime | Request model, planner interface, orchestration, structured traces | Planned |
| 2 | Agent framework | Registry, permissions, lifecycle, cancellation, agent tests | Planned |
| 3 | Knowledge engine | SQLite store, provenance, deduplication, retrieval, export | Foundation |
| 4 | Model providers | Mock + local model adapter; optional hosted adapter | Planned |
| 5 | Research system | Allowlisted sources, robots/terms awareness, limits, citations | Planned |
| 6 | Universal website studio | Requirements, design system, responsive layouts, functional components, tests | Planned |
| 7 | Evaluation & improvement | Rubrics, benchmark tasks, regression suite, measured iterations | Planned |
| 8 | Desktop application | Stable UI, settings, logs, project workspace, packaging | Planned |
| 9 | Optimisation & release | Profiling, security review, installer, reproducible release | Planned |

## Priority order

1. Make the core runtime reliable before adding autonomy.
2. Make agent permissions and tool boundaries explicit.
3. Build a useful knowledge layer with provenance.
4. Add model adapters and evaluate them on fixed tasks.
5. Focus the website agent on both visual quality and working behaviour.
6. Add iterative improvement only when evaluations can detect regressions.

## Website-agent quality gates

Every generated website should be checked for:
- Clear information architecture and intentional page sections.
- Responsive desktop, tablet, and mobile layouts.
- Working navigation, forms, buttons, and state changes.
- Accessible labels, keyboard focus, and semantic structure.
- Valid assets, no broken links, and no console errors.
- Automated tests for key user journeys.
- A written gap report and before/after evaluation.

A visually attractive screenshot alone is not a passing result.
