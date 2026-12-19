# Architecture Decision Records

## ADR-001: Three logical cores, not three mandatory processors

**Decision:** Model HIVE as Core Intelligence, Agent Intelligence, and Knowledge Intelligence boundaries inside a modular application.

**Reason:** This preserves the intended architecture while keeping the first implementation feasible on a standard Windows laptop. Process separation can be introduced later if profiling supports it.

## ADR-002: Local-first and provider-neutral

**Decision:** Keep model inference behind an interface and make optional integrations explicit.

**Reason:** Avoid vendor lock-in, keep offline tests deterministic, and let users choose local or hosted models.

## ADR-003: No unrestricted autonomous execution

**Decision:** Network access, filesystem writes, terminal execution, and external side effects require scoped policies and, where appropriate, human approval.

**Reason:** Prevent prompt injection, accidental data loss, credential exposure, and uncontrolled resource consumption.
