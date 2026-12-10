# Project memory

## Product intent & audience

- App includes a scheduled task system: users create/edit tasks with schedules (interval-based in days/weeks/hours/minutes, and cron-based), view upcoming runs, and see task cards listing next run times.
- User works diagnostically — sometimes explicitly requests discussion-only turns with no code changes; respect "no implementation" scoping when stated.

## Brand personality & voice

- No explicit brand signals yet; diagnostic responses so far are detailed, technical, root-cause oriented, with clear symptom-to-cause mapping and proposed fixes.

## Visual design & UX direction

- UI has a "create/edit task" modal that includes a schedule preview showing upcoming run times.
- A dedicated scheduled tasks page displays task cards with next-run times.
- User treats preview correctness as the reference behavior; actual scheduler/card display should match it.

## Decisions, constraints & rationale

- Architecture (inferred from code read): APScheduler-based scheduler; preview logic (`get_next_run_times`) shared by modal preview and create/edit routes; jobs registered via a separate `add_job_to_scheduler` path.
- **Known bug (diagnosed, unfixed as of last turn):** day/week interval tasks drift by 1 hour after DST transitions. Preview re-localizes wall-clock time (DST-aware) but job registration uses plain `IntervalTrigger` (absolute time arithmetic), so card display and actual runs shift; editing/re-saving rebuilds the same trigger from the original start time, so drift persists.
- **Secondary issue 1:** interval job registration hardcodes `America/Los_Angeles` timezone instead of reading the `TZ` env var used elsewhere.
- **Secondary issue 2:** scheduler has a 7-day misfire grace window with catch-up enabled — candidate for tightening to minutes.
- Cron-based tasks are unaffected (both paths use `CronTrigger` with timezone attached).
- **Agreed fix direction (not yet implemented):** convert day/week interval schedules to `CronTrigger` (e.g., `day='*/N'` or `day_of_week`) to match preview behavior; keep hour/minute intervals on `IntervalTrigger` since both paths already use absolute arithmetic there; replace hardcoded timezone with the shared `TZ`-based one.

## Open questions & assumptions

- Fix direction has been proposed but not approved/implemented — awaiting user go-ahead.
- Assumed deployment sets `TZ` env var; confirm actual production timezone.
- Confirm whether existing drifted tasks need migration/re-registration after the fix, or whether re-saving is sufficient.