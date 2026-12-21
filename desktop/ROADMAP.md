# HIVE implementation status

## Implemented in the first local release

- Separate Guardian process with owner and worker credentials, denied unknown tools, bounded agent creation, pause, lease-invalidating STOP, and lockdown.
- Local pretrained model inference using NVIDIA acceleration.
- Model-generated specialist teams, sequential execution, final synthesis, task queues and durable checkpoints.
- Persistent reviewed-memory retrieval, agent feedback scores, versioned owner-authored skills and reviewed training-data export.
- Local authenticated dashboard with CPU, RAM and GPU telemetry.
- Bounded HTTPS text retrieval from a configured domain allowlist.
- Agent-selected arithmetic and source retrieval; final answer artifacts stored in per-task folders.

## Remaining engineering and research work

### Audit milestone - 1 December 2026

Read-only inspection of the installed app and its saved history found repeated standalone greeting planner failures, a research timeout, and disconnected-client errors. The database snapshot passed `quick_check`. The source audit confirmed that network downloads held the same Guardian lock as controls. The working copy now routes standalone greetings directly, reuses saved direct answers on retry, performs downloads outside that lock, rechecks permission before saving, bounds slow response reads and tolerates disconnected replies. Ten new regression tests pass; these changes require installation before live validation.

Recent web-basics learning runs scored 4/4 both before and after the proposed lesson. They did not qualify as improvement. Next website work should follow the practical build exercises in `docs/WEB_PRACTICE_PLAN.md`, beginning only after the audit fixes are installed and live checks pass. No new website learning session or model-weight training has been run during this audit.

### Resource milestone - 30 November 2026

Implemented idle model unloading and automatic wake on the next permitted model request, model release while paused after active inference ends, and a memory recovery margin with explicit waiting messages. Regression checks cover active-call protection, pending work, learning sessions, stale task leases, shutdown, Pause/Resume and STOP during automatic wake. This is a first resource-management increment; peak RAM/VRAM savings and reload latency have not been measured on the real model in this update.

The current local release already implements the core Guardian, model, persistent colony and learning workflows described above. The historical proposal in `docs/PROJECT_MASTER_RECORD.txt` predates that implementation. Overall research-roadmap completion is not quantified: independent evaluation, OS isolation, autonomous code evolution and model-weight training remain outstanding.

1. More rigorous task evaluations, independent verifier models, evidence-level claims and contradiction tracking.
2. Semantic retrieval and memory deduplication, expiry, provenance and selective forgetting.
3. Strong OS-enforced worker isolation before allowing generated code, shell access, arbitrary browsing, desktop operations or self-modification.
4. Dependency graphs, cancellation of individual tasks, fair scheduling, context-budget adaptation, pressure-aware GPU eviction during work and broader resource scheduling. Idle/paused model eviction is implemented; in-flight preemption and OS-level quotas remain open.
5. Skill proposals with measurable evaluation, version rollback, controlled source-code evolution and experiment registry.
6. Fine-tuning with independently reviewed examples and held-out evaluations. No new HIVE model weights have been trained in this release.
7. More capable model evaluation, optional remote backends, multimodal support and advanced planning.
8. Simulation-only trading and robotics integrations, followed by separately authorized domain controls.

This release does not establish the proposal's accuracy, retention, efficiency or self-improvement targets. Those require reproducible experiments.
