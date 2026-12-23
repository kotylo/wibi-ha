# WiBi Integration Architecture

The integration authenticates Home Assistant with WiBi's SchoolFox-backed API and exposes current messages without acknowledging them during polling.

## Files

- `__init__.py` — config-entry lifecycle, token refresh scheduling, platform forwarding, and Home Assistant action registration.
- `api.py` — asynchronous authentication, inventory, message/reply retrieval, downloads, acknowledgements, class teacher rosters, and two-step parent message delivery.
- `attachments.py` — on-demand attachment downloads and atomic private local storage; returns file paths and metadata for automation responses.
- `calendar_reminders.py` — Google occurrence snapshots and checked, description-only reminder appends; rejects recurring masters and stale proposals.
- `calendar_moves.py` — checked rescheduling of one future, timed Google occurrence to a new start, keeping its duration (title and start must match); rejects recurring masters and is a no-op when already at the target.
- `calendar_removals.py` — checked deletion of one future, timed Google occurrence (title and start must match); rejects recurring masters and is a no-op for already removed instances.
- `calendar_services.py` — optional calendar action registration (snapshot, reminder append, occurrence move and removal) and adapter to Home Assistant's existing Google Calendar connection; serializes WiBi edits.
- `config_flow.py` — Home Assistant UI setup, notification and school notice options, greeting and closing lists, manual automation-event testing, and reauthentication flows.
- `notice_templates.py` — dated and undated notice wordings (Krankmeldung also has a tomorrow wording, early pickup only has timed wordings), legacy defaults, school days, time-based greeting and closing selection, and placeholder rendering and validation.
- `notice_translation.py` — free-text composition instructions for school dates and arrival estimates, structured response validation, and assembly of the localized greeting, closing and signature (app-supplied or configured German wording stays as {header}/{footer}).
- `school_free_days.py` — validation, pruning and merging of remembered school-free days (date → note) stored in the config entry; `doctor_services.py` exposes them through `set_school_free_days` and marks them in the picker days.
- `sick_days.py` — per-child days with a sent Krankmeldung (date → pupil IDs) stored in the config entry; the picker marks them and sends for that child and day are refused.
- `doctor_visit.py` — parent pupil and active teacher selection shared by all notices.
- `doctor_services.py` — compose, translate, sign, and send actions using the current parent roster. Structured translation gets one correction attempt for invalid placeholders. Signatures default to the calling HA user's display name. Config entry data holds per-user overrides, remembered school-free days, and the shared delivery cooldown.
- `frontend.py` — serves the bundled card, adds a cache-busted extra module, and persists its Lovelace resource when storage mode is active.
- `doctor-visit-card.js` — dashboard composer, swipeable day strip (first week visible, rest of the month on swipe or mouse drag, school-free days as disabled 🏖️ tiles, the child's reported sick days as disabled 🤒 tiles), per-user browser drafts with a reset button that restores the template and re-rolls the greeting and closing, editable translations shared across day and time variants of the same notice type, and send confirmation.
- `notice-editor.js` — cursor-aware plain-text editor with atomic placeholder badges, keyboard removal of a placeholder next to the caret, click-to-select placeholders, selections widened to whole placeholders (including those at the edges of a select-all), duplicate prevention and keyboard removal. Served alongside the card by `frontend.py`.
- `const.py` — integration and endpoint constants.
- `coordinator.py` — five-minute polling and conversion of inventory items into message scopes.
- `models.py` — message/scope/reply models, a raw topic/content fingerprint for edit detection, plus structured plain-text and Telegram-compatible HTML rendering.
- `notifications.py` — new-message, edited-message (`changed: true` with the previous topic and text) and incoming-reply event emission, editable YAML test-event validation, and persistent Home Assistant notifications.
- `sensor.py` — message-count sensor with recent messages in state attributes.
- `services.yaml` — UI metadata for message retrieval, attachment downloads, acknowledgement, doctor visit, late pickup, early pickup and sick notices, and optional calendar reminder, move and removal actions.
- `manifest.json` — Home Assistant integration metadata.
- `blueprints/` — automation blueprints and their installation into the configuration's blueprint folder during setup.
- `brand/` — local integration icon served by Home Assistant's Brands API.
- `strings.json` — source UI translations.
- `translations/` — localized Home Assistant UI strings.

The config flow links directly to WiBi sign-in and accepts the final WiBi SSO callback URL. It extracts the one-time synchronization token, exchanges it immediately, and persists the returned authentication payload in the config entry. The options flow controls persistent notifications, which are enabled by default, and offers both cached-message and editable YAML test-event actions. The integration refreshes and persists authentication at startup and every 23 hours.

The coordinator discovers parent pupil scopes or staff class scopes from WiBi inventory, retrieves all message pages and direct-answer replies, deduplicates them, and updates the sensor every five minutes. The notifier seeds itself from the initial result, then always fires `wibi_new_message` for each subsequently discovered incoming message or reply, and again with `changed: true` when the raw topic or content of a known incoming message changes. Known message versions (raw fingerprint plus rendered topic and text) are kept in a Home Assistant `Store` per config entry, so edits made during a restart are detected on the next poll. It creates a persistent Home Assistant notification for each item only when the `persistent_notifications` option is enabled. The integration's Configure menu can manually fire the same event with the newest cached incoming message to test automations; this does not create a persistent notification or change WiBi state. Polling is read-only. `wibi.confirm_message` acknowledges an explicit ID; `wibi.confirm_last_message` refreshes first and acknowledges the newest incoming message. Both query `MessageRelatedPupils` by message and pupil, select the logged-in user's recipient record, and run only when explicitly called. API debug logs include endpoints, statuses, record counts, and field names but omit authentication and message content. API behavior belongs in `api.py`; polling belongs in `coordinator.py`; notification behavior belongs in `notifications.py`; Home Assistant lifecycle and actions belong in `__init__.py`.

`wibi.download_attachments` explicitly lists and downloads files for a known original message, optionally selecting an exact filename. It follows the verified HTTPS file-service redirect without forwarding the API token, limits each file to 50 MiB, and returns paths under the private configuration `wibi_attachments/<entry_id>` directory. Polling does not download files. Telegram forwarding uses local file actions and requires the directory in `allowlist_external_dirs`. Direct-answer IDs are not accepted by this message-file API.
