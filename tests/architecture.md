# Tests Architecture

This folder contains unit tests and opt-in end-to-end checks for the WiBi integration.

## Files

- `test_models.py` — verifies structured plain-text conversion and Telegram-compatible HTML rendering.
- `test_calendar_reminders.py` — verifies occurrence snapshots, description-only appends, retry behavior, and rejection of series masters, stale descriptions, moved/cancelled/past/all-day events.
- `test_calendar_removals.py` — verifies single-occurrence deletion, idempotent retries, and rejection of series masters and renamed, moved, past, all-day or offset-less proposals.
- `test_calendar_moves.py` — verifies single-occurrence moves keep the duration, retries are no-ops, and series masters, renamed, moved, past, cancelled, all-day or offset-less proposals are rejected.
- `test_calendar_services.py` — verifies calendar helper registration, existing Google connection resolution, permissions, time-range validation, edit, move and removal dispatch, and refresh behavior.
- `test_api.py` — verifies direct-answer polling and the two-step parent message delivery contract.
- `test_school_free_days.py` — verifies remembered school-free days are validated, sorted, pruned, trimmed, and forgotten on request.
- `test_sick_days.py` — verifies remembered sick days are kept per child, deduplicated, pruned, and tolerant of malformed storage.
- `test_doctor_visit.py` — shared notice action fixture and unit tests for roster and first-name selection, template variants, sick notices for today, tomorrow and later days, the required early pickup time, month-long school-day bounds, remembered school-free days, configured greetings and closings, signatures, translation contracts and placeholder correction, and send throttling.
- `e2e_doctor_card.py` — Playwright/Chrome check for cursor editing, the month-long swipeable day strip, school-free day tiles, dashboard shortcut isolation, blank and saved draft restoration, inferred pickup settings, the required early pickup time, sick notice day wording, sick day tiles, wording reset with a new greeting and closing, deleting a selection with edge placeholders, selecting whole placeholders by click or partial drag, Backspace/Delete removal of adjacent placeholders, translated date selection and delivery, translation recovery, confirmation and delivery using simulated services.
- `e2e_notice_translation.py` — opt-in Chrome checks through the running Cloud AI bridge covering abbreviated weekdays, relative dates, approximate arrivals, in-progress delays, evening greetings, editable translation, name substitution, and unsupported times.
- `test_attachments.py` — verifies attachment metadata, authenticated downloads, safe redirects without token forwarding, size limits, response selection, and atomic safe file storage.
- `e2e_attachments.py` — opt-in live test in a Home Assistant Python environment; uses existing credentials, calls the registered WiBi action in an isolated instance, validates real PDF/JPEG data and unchanged acknowledgement state, and optionally sends samples through Telegram's installed file sender.
- `test_notifications.py` — verifies incoming messages and replies fire events, edited messages fire again with `changed` and the previous version (also after a restart via stored versions) while read-state changes and owned edits do not, including when persistent notifications are disabled, and that cached and editable-YAML manual tests fire valid events.
- `test_blueprints.py` — verifies the bundled blueprint uses exactly its declared inputs, requires only the AI and Telegram entities, hard-codes no entities, and is installed, updated and reloaded without touching other blueprints or blocking setup.
- `e2e_message_blueprint.py` — opt-in check in a Home Assistant Python environment; installs the blueprint in an isolated core with simulated services and runs it for minimal, full, edited, reply, owned and AI-failure cases, including the button presses.
