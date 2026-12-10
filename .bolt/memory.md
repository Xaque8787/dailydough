# Project memory

## Product intent & audience

- App includes a scheduled task system: users create/edit tasks with schedules (interval-based in days/weeks/hours/minutes, and cron-based), view upcoming runs, and see task cards listing next run times.
- User works diagnostically — frequently requests discussion-only turns with no code changes; respect "no implementation" scoping when stated.

## Brand personality & voice

- Diagnostic responses are detailed, technical, root-cause oriented, with symptom-to-cause mapping, proposed fixes, edge cases, and explicit "nothing changed" confirmation at end of discussion-only turns.
- Implementation summaries are plain-language, feature-oriented, with testing results and rollout notes; separate pre-existing issues are flagged as such rather than silently fixed.

## Visual design & UX direction

- UI has a "create/edit task" modal with a schedule preview showing upcoming run times; preview is server-computed.
- Dedicated scheduled tasks page shows task cards with next-run times.
- Preview correctness is the reference behavior; scheduler/card display must match it — unified via shared logic.

## Decisions, constraints & rationale

- Architecture: APScheduler-based scheduler; preview logic (`get_next_run_times`) shared by modal preview, create/edit routes, and job registration. Two storage layers: `scheduled_tasks` table (source of truth, incl. cached `next_run_at`) and APScheduler's `jobs.db` (derived pickled jobs). `load_scheduled_tasks()` rebuilds jobs from the table on every startup.
- **DST drift fix (implemented):** interval trigger reuses preview's re-localization (DST-aware) logic; task card, modal preview, and actual runs share one calculation. Hardcoded `America/Los_Angeles` removed — scheduler reads configured `TZ` (prod still LA). Custom trigger approach chosen over cron conversion (not equivalent for N-day/N-week intervals).
- **Cron weekday off-by-one fix (implemented):** cron weekday field now follows standard convention (0 or 7 = Sunday, 1 = Monday … 6 = Saturday) via a translator that converts the weekday position to explicit day names before handing to the library, eliminating numbering ambiguity. Form example "0 9 * * 1" now correctly runs Mondays.
- **Testing:** validated against both 2026 DST transitions (22/23 checks pass) for interval logic; 21/21 checks pass for weekday fix (single days, ranges/weekdays-only, lists, day names like "mon", every-other-day patterns, invalid weekday rejection, DST stability for Monday tasks).
- **Migration (settled):** no data migration needed — restart rebuilds jobs from table; `next_run_at` self-corrects via `sync_next_run_times()`. Accepted risk: stale pickled jobs may fire once during upgrade window.
- Missed-run misfire grace window (7 days) left unchanged; tightening to minutes remains an optional future change.
- Release-note candidates: (a) users who manually shifted start times by an hour to compensate for the DST bug must revert; (b) users who entered weekday numbers under the old off-by-one behavior (e.g. typed 0 expecting Monday) must update to standard numbers or tasks will run a day earlier. Restart applies both fixes to existing tasks.

## Open questions & assumptions

- Confirm production `TZ` is actually LA — if not, deployed TZ fix shifts interval task times visibly.
- Confirm whether any users applied manual workaround times or nonstandard weekday numbers (release-note candidates above).