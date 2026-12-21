# Verification - audit fixes, 1 December 2026

The combined working copy passed 186 Python tests (204 discovered; 18 optional browser checks skipped). Ten new audit tests cover standalone greetings, preserving compound requests, retrying a saved direct answer, slow downloads concurrent with Pause/Stop/health checks, rejecting revoked results, releasing network capacity on errors, disconnected clients, source reading deadlines, byte limits, HTTPS policy and redirects. Existing source caching and learning permission tests also pass.

The installed app's database snapshot passed `PRAGMA quick_check`. The live UI confirmed the saved greeting planner failures. Network/API calls from this execution environment are blocked, so live model calls were not used for these regression tests; network behavior is tested with controlled responses and coordinated threads. No claim of a bug-free app, a passing real-browser suite, successful new training or measured GPU savings is made. The installer has not yet been run against the Desktop app.

# Earlier verification - resource management, 30 November 2026

The updated source passed 176 Python tests (194 discovered; 18 opt-in browser tests skipped), 18 dashboard/client logic checks, and six separate updater tests. The Python suite includes 12 new resource lifecycle regressions covering idle unloading, automatic wake, paused release, active-request protection, pending work, learning sessions, memory recovery, expired leases, shutdown, and Stop/Pause during startup.

The optional real-browser run was attempted but interrupted after checker failures/timeouts. A separate known-good fixture returned `unavailable` after a bounded 10-second diagnostic timeout. No passing real-browser result is claimed for this session. Browser verification code and dashboard UI code were not changed by this resource update.

Model lifecycle tests use controlled fake processes and requests, not the Qwen runtime. Actual GPU/RAM savings, cold-start latency, and a complete model-backed chat after wake still need measurement on the installed app. Checks ran against an isolated working copy and test databases; the Desktop installation was not changed. The updater checks source hashes before replacing files, saves backups, preserves existing configuration and user data, refuses a running installation, and rolls back replaced files on a write failure.

Commands used: `.venv\\Scripts\\python.exe -B -m unittest discover -s tests -v`, `node --test tests/test_dashboard.cjs`, and `python -B -m unittest test_hive_updater -v` in the package folder for the updater tests.

# Earlier verification - website skills and browser feedback

111 Python tests pass (including five real isolated-browser cases), along with 13 client checks. The final full run passed 110 tests; the subsequent recovery regression brings the suite to 111 and passed with all 13 workflow tests.

The website upgrade adds persistent design, interaction and free-tool workflows. Tests cover skill relevance and persistence, topic-specific MDN source selection, draft repair, exact-byte receipts, rejecting stale verification after file changes, interrupted work, bounded edits and truthful result notices. Client checks verify that another file, stale checksum, historical prose or injected finding cannot earn a success badge.

Opt-in real browser tests (`HIVE_TEST_BROWSER=1`) exercise responsive fixtures, deliberately broken labels/links/layout/scripts, blocked network and origin storage, and a hung script whose checker process tree is stopped by the watchdog. Automated checks are limited observations, not proof of visual appeal or full functionality. The separate model exercise runs in a Codex test folder; no example website is created in the owner's HIVE project history.

The local model's first practice drafts exposed output-length failures and broken interactions. The flow now allows one complete-generation recovery plus a separate browser-guided repair. Large drafts receive bounded exact text edits so the model need not regenerate the entire file. A failed or incomplete check remains visible; it is never promoted to a fully verified website.

## Earlier agent reuse and taught skills verification

75 isolated Python tests and 10 client checks pass for the current version. Coverage includes capability-based reuse across unrelated topics, stable task-specific instructions, preserved alias feedback, required outcome review, schema migration, persistent curriculum selection, actual folder creation, path confinement, source-link preservation, and the existing Guardian/desktop/warehouse checks.

Live checks: an agent-selection explanation used no specialists; two research topics reused the same researcher and reviewer; a relative project folder was created and verified. The original research check exposed source drift, and another request produced a prose-only plan. Explicit research routing and owner-link preservation corrected these. The final check reads the requested Python documentation. Five taught skills persisted across restart. Migration preserved task/message/knowledge contents and archived 32 overlapping definitions. There are now nine reusable roles, including the new folder organizer.

The agent UI and archive toggle passed in a real test browser, with no frontend errors. These checks do not prove arbitrary future generated software is correct or that the underlying model weights were trained. API code can be written but is not executed or deployed by HIVE.

## Earlier desktop verification

58 isolated Python tests and six client-logic checks pass. Tests cover policy controls, persistent data, warehouse deduplication, reference provenance, rejecting unsupported capabilities, honouring offline work, direct answers, creating goal-specific specialists, calculation and general file writing, agent deletion without knowledge loss, and background scheduling/yielding. Additional checks cover desktop launch/reuse, authenticated local startup, restoring a stopped service, real saved-file requirements, path confinement, planner validation, and historical text-only labels.

The Windows desktop window was opened and visually inspected. Reopening focused the existing window without creating a duplicate. Layout checks at 1300×820, 1100×760 and 900×650 kept the chat composer visible with no horizontal overflow. Saved-result controls were checked in Chat and Task details; previews retain isolated-script restrictions, and unauthenticated downloads are denied. Native Windows Save As was not separately exercised.

Live verification results are recorded separately in the Codex workspace. These functional checks do not establish general intelligence, model-weight learning, independent factual verification, or arbitrary operating-system control. Model reviews are provisional.

Live checks passed: direct maths answered without agents; an offline seven-day study plan was created by chosen specialists and saved as Markdown with the correct 315-minute total; general research selected relevant sources on spacing/distributed practice. Research checkpoints survived restart and retry. An initial unrelated-memory planning failure and an overly long review were identified and corrected; the earlier cancelled validation remains in history.
