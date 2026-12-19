# HIVE Architecture

## 1. System overview

HIVE uses three cooperating logical cores. They may run in one Python process initially and can be separated into services only when measurements justify the added complexity.

### Core Intelligence
Responsible for request parsing, planning, policy checks, capability routing, execution state, and result synthesis. It does not directly own every tool implementation.

### Agent Intelligence
A collection of specialist capabilities that implement a common agent contract. Initial examples include research, software engineering, website design, data analysis, and quality review. Agents should be independently testable and expose declared capabilities.

### Knowledge Intelligence
Responsible for source registration, normalization, metadata, local persistence, retrieval, and future indexing. Imported material must retain provenance and access restrictions. Knowledge storage is not the same as model training.

## 2. Request lifecycle

1. Receive a user request and validate its size and structure.
2. Identify the requested capability.
3. Check policy and required permissions.
4. Select a registered agent.
5. Execute with bounded resources and a traceable context.
6. Validate the output against task-specific criteria.
7. Store only approved, appropriately licensed knowledge.
8. Return the result with limitations and evidence.

## 3. Provider boundary

Model providers implement a common interface. The first release uses a deterministic mock provider so tests run offline. Local inference and hosted APIs will be optional adapters added behind this boundary.

## 4. Resource strategy

- Conservative default concurrency.
- Lazy model loading; never load every model at startup.
- Configurable context and output limits.
- Cache only where correctness and privacy permit.
- Support CPU-only mode and optional GPU acceleration.
- Measure peak RAM, VRAM, latency, and throughput before optimisation claims.

## 5. Trust boundaries

User prompts, model outputs, plugins, external pages, and imported files are untrusted. Tool execution must be mediated by policy. The initial foundation does not provide autonomous shell execution, unrestricted browsing, or autonomous publishing.
