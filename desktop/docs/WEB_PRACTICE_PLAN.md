# HIVE website-development practice

Prepared 1 December 2026. Status: ready to run after installation and live smoke checks; not completed training.

## Entry checks

Install the audit update and restart HIVE. In a new chat, send `hi`; it should produce a greeting without a team or planner error. Confirm that ordinary chat remains available. Check one small saved HTML result before running a longer exercise. Do not start a new learning session while a blocking error remains.

The latest recorded web-basics quizzes already scored 4/4 before and after learning. More repetitions of that quiz alone would not demonstrate improvement. The exercises below test saved artifacts and real behavior, not just multiple-choice answers.

## Exercise 1: small checklist

Prompt:

> Create one self-contained offline HTML attendance checklist for exactly 6 fictional students. Clearly label the names as demo data. Include a labeled search field, a checkbox for each student, numeric present/total/remaining counts, Mark all present, and Reset. Preserve each student's selection while filtering and after clearing search. Show a useful no-results message and hide it when results return. Reset must clear all selections and the search field. Use a simple responsive layout, no network or backend, and no extra features. Save the HTML and report the actual browser-check results.

Check: six distinct records; toggling the first and last updates counts; search does not change global totals or attach selection to another record; Mark all covers hidden records; Reset clears selection and search; no horizontal overflow at mobile and desktop sizes. An unavailable browser checker is an incomplete result, not a pass.

## Exercise 2: transfer to a different collection

Prompt:

> Create one offline HTML catalog for exactly 9 fictional books, labeled demo data. Give each book a stable ID, title and short description. Include a labeled case-insensitive search across title and description, a clear-search control, and a no-results message that disappears when the search is cleared. Use semantic HTML, visible keyboard focus and a responsive grid. Keep everything in one file with no external services. Save it and distinguish automated browser findings from features that still require a manual check.

Check: nine distinct books, search and clearing, keyboard access, correct empty state, mobile layout, real file existence and checksum-bound browser evidence. Manual checks are required for any behavior the fixed checker does not cover.

## Exercise 3: larger checklist

After both smaller exercises pass, repeat the checklist requirements with 35 fictional volunteers and a different visual brief. Add restrained transitions and reduced-motion support. Preserve the exact requested count and earlier passing behavior. If generation reaches its output limit, record the failing stage and fix that limit before repeating the same large request.

## Learning record

For every attempt retain the prompt, saved artifact/checksum, checks actually run, failures, repair changes and final result. Compare a proposed reusable lesson on a different held-out build, preserving earlier passing behavior. Keep a lesson only if measured results improve. Do not use a model's review alone as proof of a working website; do not label an unchanged score as an improvement.

This is workflow and artifact practice. It does not fine-tune Qwen weights or establish general website-development competence.
