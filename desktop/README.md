# HIVE AI

HIVE uses one local Qwen3 4B model as a conversational controller, a shared knowledge warehouse, and goal-specific specialist agents. It is not a collection of separately trained agent models.

## Open HIVE

Double-click **Start HIVE.cmd** to open the separate **HIVE AI** desktop window. It uses a light lavender and cream interface with no browser tab or address bar. Press **Resume** if paused. Use **Chat** to describe the result you want. New chat starts a separate conversation; previous conversations remain in the sidebar. Normal questions do not require a source URL. Restart begins paused.

Reopening the launcher focuses the existing window. Closing the window leaves HIVE's local engine and enabled idle learning running; use **Stop HIVE.cmd** to shut down. The Windows interface uses pywebview and Microsoft Edge WebView2 Runtime. Run **Setup HIVE.cmd** if desktop dependencies are missing.

## How tasks work

Standalone greetings are answered directly without starting a model planner or agents. A greeting followed by a request still enters normal planning. Retrying an interrupted saved direct answer reuses that answer instead of generating a different one.

The main brain reads the conversation, relevant warehouse references and taught operating skills. It chooses either a direct answer with no agents or a bounded work plan with up to three assignments plus an outcome reviewer. The registry reuses agents by actual tool capability, independently of topic or step name. Two different online searches use the same research agent; Python and HTML writing use separate capabilities. A new definition is added only when a required supported capability has no existing agent. Task-specific instructions stay in the task. Chat shows which agents were reused or created and why. Plans and completed steps persist across restarts; failed chat tasks can be retried with **Retry saved work**.

Earlier duplicate definitions are archived, preserving task history and shared knowledge. Agent colony shows the reusable pool by default; **Show archived** reveals earlier definitions. Owner ratings follow the canonical agent. Negative feedback flags the same agent for outcome review rather than spawning a duplicate to erase its record. A positive revised rating can clear that flag.

Eight persistent taught workflows cover agent selection/reuse, research, games, APIs, folders, customized website design, useful website interactions, and free web tools with quality checks. Relevant workflows are supplied to the planner and working agents from the central skills database, including owner-edited versions. These are source-linked operating skills, not model-weight training. Teaching questions receive explanations without creating projects. API lessons cover contracts, validation, errors and test design; HIVE can save Python source but cannot start or deploy the generated API.

The folder tool creates relative directories inside `projects/<task-id>/`, verifies their actual location and reports an existing directory without overwriting it. Absolute paths, traversal, reserved Windows names and folder links are rejected. It does not create folders on arbitrary Desktop or system paths.

Available specialist tools are reasoning/drafting, permitted online research, numeric arithmetic, and writing a new Markdown, text, JSON, CSV, Python-source, or self-contained HTML file. Files are saved under `projects/<task-id>/`. **Open / Play** opens an interactive HTML result inside HIVE, **Save a copy** downloads the file, and **Show saved file** reveals its folder. These actions appear in both Chat and Task details. Python source is syntax-checked, not executed. JSON is parsed; HTML receives structural and bounded browser checks. The outcome reviewer receives an excerpt of the actual saved file and a checksum. These checks do not prove every requested feature works. Unsupported actions must be disclosed rather than claimed as completed.

## Website-building skills

The existing HTML agent uses a custom brief, consistent visual styling, responsive layouts, accessible controls and useful native interactions. Supported local features include search, filters, tabs, editable lists, charts, calculators and form feedback using HTML/CSS/JavaScript and inline SVG. No paid API or CDN is needed. Missing web knowledge can be researched using topic-specific MDN references for layout, forms, accessibility and interactions, with evidence stored centrally.

Before writing HTML, HIVE plans the data, interactions, design, motion and completion checks. The writer receives three relevant website lessons. Explicit numeric collection sizes and supported search, checklist, bulk/reset and motion requirements are carried into a fixed browser checker. The count comes from the owner's request, not the model's claims. For example, a 35-person checklist must actually contain 35 distinct records. Compact generation must preserve the full requested content.

The Playwright checker opens the draft offline at 390×844 and 1440×900. It checks layout, metadata, control names, links and script errors. For supported list requirements it also tests real checkbox state, counters, search, preserved selection and requested bulk/reset actions. Requested motion is observed with both normal and reduced-motion preferences. Concrete findings feed up to two repair attempts. A repair cannot replace a draft if it breaks a previously passing feature. The complete request and draft are never silently truncated to fit the model.

For explicitly counted collections, HIVE generates the interface and JavaScript in separate focused steps. It checks that required controls actually exist before generating their behavior, then assembles one HTML file. Both stages are model-generated and use the shared lessons. No attendance website template is installed. Duplicate HTML assignments are combined into one writer. Website generations have a bounded 12-minute response window for slower local inference. A failed exact-text repair can fall back to a complete rewrite when the draft fits the context budget.

Interface validation rejects placeholder rows and requires numeric counter values before behavior generation. The document wrapper supplies metadata, hidden-element behavior and a reduced-motion CSS guard. Browser evidence determines the website review and the **Needs fixes**, **Unchecked draft** or **Checked draft** badge. Website calls use the [Qwen3 GGUF non-thinking sampling guidance](https://huggingface.co/Qwen/Qwen3-4B-GGUF#best-practices); controlled Learning Mode evaluations retain their separate settings.

The result includes a checksum-bound receipt and shows **Saved draft — needs attention** or **Browser checks unavailable** when appropriate. These are bounded checks for supported patterns, not a complete interpretation of every request, a visual design score, full accessibility audit or backend test. Only installed Chrome or Edge is used. The checker blocks network access, storage, downloads and popups, keeps the browser sandbox enabled, and stops a hung helper after 40 seconds. Website lesson v2 upgrades preserve earlier versions and owner edits. Learning Mode's website-fundamentals quiz remains a knowledge exercise; actual build exercises have their own browser evidence.

Current deliverables are self-contained frontend files. Real accounts, payments, shared databases, sent emails, live integrations and public hosting still require a backend or service setup; HIVE must label demonstrations honestly. Isolated previews do not support localStorage/sessionStorage or native alert/confirm/prompt dialogs. Saved skills improve HIVE's workflow and retrieval; they do not change Qwen's weights or guarantee professional results for every request.

New Task details submissions use the same adaptive planner as Chat. Clear requests to create apps, games, scripts or saved files require a write step and an existing result file before completion. Earlier legacy tasks remain in history and show **Text only** when they saved no artifact; their old completion claims were not proof of a working file. **Run with current tools** starts a fresh task without rewriting that history.

HIVE does not have arbitrary laptop control, shell execution, software installation, account messaging, deployment, purchasing, or model-training tools. Creating a specialist gives it a role and instructions, not new permissions or model weights. The model can still choose a poor plan or make factual errors.

## Shared warehouse

`data/hive.sqlite3` stores conversations, plans, observations, knowledge notes, and source metadata. Source documents are stored once by content hash in the `documents` table; `source_locations` records their URLs and retrieval times. Tasks and notes refer to document IDs. Agent records contain roles, instructions and usage information, not private copies of the source library.

Research selects an exact existing source excerpt, and the Guardian checks that excerpt before saving a source-linked note. This verifies provenance, not the truth of every summary statement. Notes remain visibly provisional until reviewed. Approved, provisionally retained, and source-linked entries can be retrieved by keyword matching. Rejecting a note excludes it from subsequent retrieval. Agent colony provides **Delete saved agent**, which preserves shared knowledge and history; agents currently in use cannot be deleted.

## Learning Mode

Press **Resume** to load the model, then click **Learning Mode**. Under **Skills & learning** you can choose a topic, a time limit and the number of practice rounds. Automatic selection uses recent failures and earlier results. A session holds ordinary work at its last saved step and pauses chat submissions. **Exit learning** returns to normal work. The session also ends at its time or round limit.

Each round compares the current instructions with a proposed lesson on four separate exercises. HIVE practises agent selection, structured data checks or website fundamentals. It keeps a lesson when the new instructions pass at least three exercises, improve the score, and preserve every earlier pass. The report shows both scores, example answers, checks and the source documents actually read. Retained lessons enter relevant normal chats and agent tasks automatically. The scores describe these exercises. Learning Mode updates saved operating instructions. Model weights require a separate training process.

HIVE now tries each proposed lesson on its practice exercises before the separate evaluation. If the first proposal fails a practice check, it can revise the lesson once. It keeps the stronger practice proposal and records both trial scores. Each completed exercise is saved so an interrupted round can resume.

For an exact local data check in normal Chat, ask “Check these invoice rows and total” followed by a JSON array. Each row must contain `name`, `quantity` and `unit_price`. HIVE validates all rows and computes the sum using decimal arithmetic. Quantity must be a nonnegative integer, and price must be a finite nonnegative number with up to 12 decimal places. Invalid rows, duplicate fields and quoted numeric values produce an explanation. The final sum uses two decimal places with halves rounded up. This checker supports up to 100 rows and a total of one trillion.

## Idle reading

Idle learning is enabled under **Knowledge warehouse** and can be switched off. While HIVE is running and ready, it can choose a useful topic based on recent interests, search reference sources, read, and save source-linked knowledge. It starts after five idle minutes, at most once per hour and four times per UTC day. It yields to chat or typing activity between operations; an in-progress generation may finish first. Source collection is bounded and pauses at the configured warehouse size budget. It cannot write projects while doing idle research.

Research currently uses Wikipedia search and configured documentation/news sources, with at most two fetched pages per research step. HTTPS domains are controlled in `config.json`; it is not unrestricted web browsing. Failed network retrieval is reported. Existing model knowledge and stored references remain usable offline.

Research downloads run outside the Guardian's policy lock. Pause, Stop and health checks can respond while a public source is slow. Before storing a result, the Guardian checks the task's current permission again; paused or cancelled work cannot commit that response. A previously authorized read may finish, but its result is discarded if its lease is no longer valid. Source reads retain size, HTTPS-domain and redirect restrictions, with a read-time budget for trickling responses. Disconnected clients no longer trigger a second failed error reply.

## Controls and data

HIVE releases the local model after five minutes with no active or pending work. System status then shows **Sleeping - loads when needed**. The next model request loads it automatically; the Guardian mode, saved tasks and conversations are preserved. Idle reading can also wake it when enabled. An active Learning Mode session keeps it loaded until that session ends.

**Pause** now releases the model after any active inference request finishes. **Resume** reloads it and continues saved work. Pause still takes effect between operations; use **Stop now** to cancel work and terminate model inference. Automatic wake never changes Guardian control mode or revives cancelled tasks.

The memory gate waits below 1,800 MB of available system RAM and resumes after 2,056 MB is available, avoiding repeated starts and pauses near the threshold. Its activity message reports the available and required memory. In `config.json`, `model_idle_unload_seconds` controls idle unloading (300 by default; 0 disables automatic idle unloading) and `memory_recovery_margin_mb` sets the recovery margin (256 by default). Existing configurations that omit these keys use the same defaults. These controls release model memory while idle or paused; they do not impose an OS-level CPU/RAM cap or reduce the model's peak inference requirements. The first answer after sleeping includes model startup time.

Pause prevents new worker operations without discarding completed steps. Stop now and Lockdown revoke outstanding task permissions and cancel pending work. Resume does not revive cancelled tasks. The Guardian runs in a separate process, and all services bind to localhost with authentication. Generated previews run with an isolated browser policy.

Keep `data/dashboard-key.txt` and `data/dashboard-url.txt` private. Model files, runtime files and user data are local to this project, which is inside your OneDrive folder and may sync according to your Windows settings. Do not run the same SQLite database simultaneously on multiple computers.

## Development

Run `.venv\Scripts\python.exe -m unittest discover -s tests -v` and `node --test tests/test_dashboard.cjs`. Model inference uses llama.cpp with Qwen3-4B-Q4_K_M, an 8192-token context, and GPU offload suited to the 4 GB RTX 3050. Dependencies and downloaded model/runtime hashes are recorded in the existing lockfile and runtime manifest. See `THIRD_PARTY.md`.
