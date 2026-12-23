# Bundled Blueprints Architecture

Automation blueprints that the integration offers in the Home Assistant automation editor.

## Files

- `__init__.py` — copies new or changed blueprints to `<config>/blueprints/automation/wibi/` during setup and reloads automations when a file was written. Home Assistant has no built-in way for an integration to provide blueprints. Installed copies always match the bundled files; other files in that folder are left alone.
- `message_assistant.yaml` — AI summary of each incoming message, Telegram forwarding, optional speech and attachments, and confirmed calendar proposals (reminders, pickups, moved dates, school-run removal). Only the AI Task entity and the Telegram chat are required inputs; without a calendar it proposes nothing.

Keep the file name `message_assistant.yaml` and its input names stable: existing automations refer to them. Give every new input a default.
