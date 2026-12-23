# Repository Architecture

This repository contains a Home Assistant integration for reading and acknowledging WiBi messages and sending appointment, late or early pickup and sick notices to class teachers.

## Current structure

- `AGENTS.md` — development and documentation guidance for coding agents.
- `README.md` — setup, actions, and automation examples, including Telegram confirmation of AI-proposed calendar events, reminders on existing occurrences, and removal of school runs on school-free days.
- `private/` — ignored local files that are kept outside version control.
- `calendar-daily-summary.yaml` — replacement action sequence that fetches a full calendar day, filters individual events, and generates one AI briefing using all remaining occurrences.
- `.gitignore` — files excluded from version control.
- `.gitattributes` — keeps text files on LF line endings on every platform.
- `.env.example` — anonymized deployment configuration template; the real ignored values live in `.env`.
- `copy-to-server.ps1` — validated, staged SSH deployment of the WiBi component with backup/rollback behavior.
- `custom_components/` — Home Assistant custom integrations; contains WiBi authentication, polling, notifications, entities, actions, and the bundled automation blueprint.
- `tests/` — focused unit tests and opt-in end-to-end checks, including the blueprint in a real Home Assistant core and school notice translation through the running Cloud AI bridge.

Implementation folders will be documented here as they are introduced. Each new project folder must also contain its own concise `architecture.md`.
