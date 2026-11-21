# Tests Architecture

This folder contains unit tests and opt-in end-to-end checks for the WiBi integration.

## Files

- `test_models.py` — verifies structured plain-text conversion and Telegram-compatible HTML rendering.
- `test_calendar_reminders.py` — verifies occurrence snapshots, description-only appends, retry behavior, and rejection of series masters, stale descriptions, moved/cancelled/past/all-day events.
- `test_calendar_services.py` — verifies calendar helper registration, existing Google connection resolution, permissions, time-range validation, edit dispatch, and refresh behavior.
- `test_api.py` — verifies direct-answer polling and the two-step parent message delivery contract.
- `test_doctor_visit.py` — shared notice action fixture and unit tests for roster and first-name selection, template variants, school-day bounds, configured greetings and closings, signatures, translation contracts and placeholder correction, and send throttling.
- `e2e_doctor_card.py` — Playwright/Chrome check for cursor editing, dashboard shortcut isolation, blank and saved draft restoration, inferred pickup settings, translated date selection and delivery, translation recovery, confirmation and delivery using simulated services.
- `e2e_notice_translation.py` — opt-in Chrome checks through the running Cloud AI bridge covering abbreviated weekdays, relative dates, approximate arrivals, in-progress delays, evening greetings, editable translation, name substitution, and unsupported times.
- `test_attachments.py` — verifies attachment metadata, authenticated downloads, safe redirects without token forwarding, size limits, response selection, and atomic safe file storage.
- `e2e_attachments.py` — opt-in live test in a Home Assistant Python environment; uses existing credentials, calls the registered WiBi action in an isolated instance, validates real PDF/JPEG data and unchanged acknowledgement state, and optionally sends samples through Telegram's installed file sender.
- `test_notifications.py` — verifies incoming messages and replies fire events, including when persistent notifications are disabled, and that cached and editable-YAML manual tests fire valid events.
