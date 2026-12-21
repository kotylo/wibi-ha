"""Home Assistant actions for composing, translating and sending parent notices."""

import asyncio
from datetime import timedelta
from functools import partial
from math import ceil
from time import time as timestamp

import voluptuous as vol

from homeassistant.core import ServiceCall, SupportsResponse
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.util import dt as dt_util

from .api import WibiAuthenticationError, WibiError
from .const import APPLICATION_TYPE, DOMAIN
from .doctor_visit import (
    active_teachers,
    current_pupils,
    select_pupil,
    selected_teachers,
)
from .notice_templates import (
    NOTICES,
    TIME_SLOTS,
    Notice,
    NoticePlaceholderError,
    known_letter_parts,
    letter_choices,
    letter_parts,
    notice_options,
    open_day,
    render_message,
    school_days,
    script_value,
    translation_text,
    validate_template,
)
from .notice_translation import compose_instructions, composed_notice
from .school_free_days import upcoming_school_free_days, update_school_free_days
from .sick_days import add_sick_day, sick_dates


def async_register_doctor_services(hass, entry):
    """Bind actions to the single configured WiBi account."""
    client = entry.runtime_data.client
    options = notice_options(entry.options)
    delivery_lock = asyncio.Lock()

    async def parent_name(call):
        user_id = call.context.user_id
        if not user_id:
            return ""
        if override := entry.data.get("parent_names", {}).get(user_id):
            return override
        user = await hass.auth.async_get_user(user_id)
        return (user.name or "").strip() if user and not user.system_generated else ""

    async def save_name(call):
        user_id = call.context.user_id
        if not user_id:
            raise ValueError("Sign in to set your parent name.")
        names = dict(entry.data.get("parent_names", {}))
        name = call.data["name"].strip()
        if name:
            names[user_id] = name
        else:
            names.pop(user_id, None)
        hass.config_entries.async_update_entry(
            entry, data={**entry.data, "parent_names": names}
        )
        return {"name": await parent_name(call)}

    def picker_days(today, pupil=None):
        free = upcoming_school_free_days(entry.data.get("school_free_days"), today)
        sick = sick_dates(
            entry.data.get("sick_days"), today, pupil["id"] if pupil else None
        )
        return school_days(today, free, sick)

    async def set_school_free(call):
        today = dt_util.now().date()
        days = update_school_free_days(
            entry.data.get("school_free_days"),
            call.data["dates"],
            today,
            note=call.data.get("note", ""),
            school_free=call.data.get("school_free", True),
        )
        hass.config_entries.async_update_entry(
            entry, data={**entry.data, "school_free_days": days}
        )
        return {
            "school_free_days": [
                {"date": day, "note": note} for day, note in days.items()
            ]
        }

    def wait_seconds():
        return max(0, ceil(entry.data.get("last_notice_at", 0) + 60 - timestamp()))

    scope_fields = {
        vol.Optional("pupil_id"): cv.string,
        vol.Optional("class_id"): cv.string,
    }

    async def pupils():
        if client.user.get("actorType") != "Parent":
            raise ValueError("A WiBi parent account is required.")
        return current_pupils(await client.async_get_inventory(), APPLICATION_TYPE)

    async def roster(pupil):
        return active_teachers(await client.async_get_class_teachers(pupil["class_id"]))

    async def context(call):
        choices = await pupils()
        selected = None
        if call.data or len(choices) == 1:
            selected = select_pupil(choices, **call.data)
        now = dt_util.now()
        midnight = (now + timedelta(days=1)).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        signature = await parent_name(call)
        return {
            "days": picker_days(now.date(), selected),
            "next_day_at": midnight.timestamp(),
            "parent_name": signature,
            "letter": letter_parts(options, now.hour, bool(signature)),
            # The card re-rolls the greeting and closing locally when the wording is reset.
            "letter_choices": letter_choices(options, now.hour, bool(signature)),
            "cooldown_seconds": wait_seconds(),
            "pupils": choices,
            "pupil": selected,
            "teachers": await roster(selected) if selected else [],
            "template": options["doctor_template"],
            "topic": NOTICES["doctor_visit"].topic,
            "notices": {
                kind: {
                    "topic": notice.topic,
                    "time_field": notice.time_field,
                    "time_required": notice.time_required,
                    **{
                        variant: options[option]
                        for variant, (option, _, _) in notice.variants().items()
                    },
                }
                for kind, notice in NOTICES.items()
            },
            "time_slots": list(TIME_SLOTS),
            "translation_available": bool(options.get("llm_script")),
            "target_language": options["target_language"],
        }

    async def translate(call):
        script = options.get("llm_script", "")
        if not script.startswith("script."):
            raise ValueError("Select a translation script in the WiBi settings.")
        draft = call.data["template"]
        if not draft.strip():
            raise ValueError("Enter a message to translate.")
        now = dt_util.now()
        signed = bool(await parent_name(call))
        kind = call.data.get("kind")
        if kind:
            default_parts = (
                letter_parts(options, now.hour, signed, prefer_timed=True)
                if options["target_language"].strip().casefold()
                in ("german", "deutsch")
                else {}
            )
            # German greetings and closings the app knows stay placeholders in the result.
            known = known_letter_parts(options) if default_parts else {}
            today = now.date().isoformat()
            weekdays = {
                d["date"]: d["label"]
                for d in picker_days(now.date())
                if open_day(d)
            }
            day = call.data.get("day", next(iter(weekdays)))
            if day not in weekdays:
                raise ValueError("Choose a weekday in the current seven-day picker.")
            instructions = compose_instructions(
                kind,
                call.data.get("time", "unknown"),
                day,
                today,
                weekdays,
                signed,
                default_parts,
            )
        else:
            # Template-only automations keep their existing plain-text script contract.
            time_field = next(
                (
                    n.time_field
                    for n in NOTICES.values()
                    if n.time_field and "{" + n.time_field + "}" in draft
                ),
                None,
            )
            validate_template(draft, time_field, "{day}" in draft)
            instructions = (
                "Return only translated plain text. Replace {header} and {footer} with actual "
                "greeting and closing text. Keep all other placeholders exactly once. "
                + (
                    "You may sign a new closing with {name} once."
                    if signed
                    else "Do not invent a signature."
                )
            )
            parts = letter_parts(options, now.hour, signed and "{name}" not in draft)
            instructions += (
                " Translate and retain any existing greeting and closing. Add one of each only if missing. "
                "For missing parts, vary the phrasing for the time and target language. "
                f"Possible styles to adapt: {parts['header']} / {parts['footer']}."
            )
        prompt = (
            f"Translate the following school message into {options['target_language']}. "
            f"Source language setting: {options['source_language']}. "
            f"The sender's local time is {now:%H:%M}. {instructions} "
            "Preserve paragraphs. After a German greeting "
            "ending with a comma, start the next paragraph with a lowercase word (e.g. wegen or ich), "
            "unless it starts with a proper name, a noun, or another word that requires capitalization.\n\nDraft:\n"
            + draft
        )

        async def translate_prompt(text):
            response = await hass.services.async_call(
                "script",
                script.removeprefix("script."),
                {"prompt": text},
                blocking=True,
                return_response=True,
                context=call.context,
            )
            return script_value(response, options["response_path"])

        value = await translate_prompt(prompt)
        if kind:
            try:
                return composed_notice(
                    value, day, today, weekdays, signed, default_parts, known
                )
            except NoticePlaceholderError as err:
                corrected = await translate_prompt(
                    f"{prompt}\n\nYour previous response failed placeholder validation: {err}\n"
                    f"Previous response: {value}\n"
                    "Return the complete corrected JSON. Keep the inferred kind, time and day "
                    "and fix the template so it matches those choices."
                )
                return composed_notice(
                    corrected, day, today, weekdays, signed, default_parts, known
                )
        return {
            "template": translation_text(value, options["response_path"], draft, signed)
        }

    async def send(notice: Notice, call):
        data = call.data
        time = data.get(notice.time_field) or "unknown"
        if notice.time_required and time == "unknown":
            raise ValueError("Choose a time. This notice cannot be sent without one.")
        pupil = select_pupil(await pupils(), data.get("pupil_id"), data.get("class_id"))
        now = dt_util.now()
        day = ""
        dated = tomorrow = False
        days = picker_days(now.date(), pupil)
        if days[0].get("sick") and "day" not in data:
            raise ValueError(f"{pupil['first_name']} is already reported sick today.")
        if "day" in data:
            selected = next((d for d in days if d["date"] == data["day"]), None)
            if selected is not None and selected.get("school_free"):
                raise ValueError("There is no school that day. Choose another day.")
            if selected is not None and selected.get("sick"):
                raise ValueError(
                    f"{pupil['first_name']} is already reported sick that day. Choose another day."
                )
            if selected is None or not open_day(selected):
                raise ValueError(
                    "Choose a weekday in the current picker. Reload the roster."
                )
            day = selected["label"]
            dated = selected["date"] != days[0]["date"]
            tomorrow = notice.tomorrow and selected["date"] == days[1]["date"]
        option = notice.option(time != "unknown", dated, tomorrow)
        template = data.get("template", options[option])
        parent = await parent_name(call)
        body = render_message(
            template,
            pupil["first_name"],
            time,
            notice.time_field,
            day,
            parent,
            letter_parts(options, now.hour, bool(parent) and "{name}" not in template),
            # The tomorrow wording names the day itself, so {day} stays optional.
            dated=dated and not tomorrow,
        )
        if "expected_message" in data and body != data["expected_message"]:
            raise ValueError("The message changed. Reload and review the preview.")
        teachers = await roster(pupil)
        ids = selected_teachers(teachers, data.get("teacher_ids"))
        if delivery_lock.locked():
            raise ValueError("A school notice is already being sent.")
        async with delivery_lock:
            wait = wait_seconds()
            if wait:
                raise ValueError(
                    f"Wait {wait} seconds before sending another school notice."
                )
            try:
                message_id = await client.async_send_parent_message(
                    school_id=pupil["school_id"],
                    class_id=pupil["class_id"],
                    pupil_id=pupil["id"],
                    topic=notice.topic,
                    body=body,
                    teacher_ids=ids,
                    all_selected=len(ids) == len(teachers),
                )
            finally:
                # A lost delivery response may still mean the message reached WiBi.
                hass.config_entries.async_update_entry(
                    entry, data={**entry.data, "last_notice_at": timestamp()}
                )
        if notice.blocks_day:
            # No other notice makes sense for a child who is home sick that day.
            hass.config_entries.async_update_entry(
                entry,
                data={
                    **entry.data,
                    "sick_days": add_sick_day(
                        entry.data.get("sick_days"),
                        data.get("day", days[0]["date"]),
                        pupil["id"],
                        now.date(),
                    ),
                },
            )
        return {"message_id": message_id, "teacher_ids": ids}

    def register(name, handler, fields, supports_response):
        async def checked(call: ServiceCall):
            try:
                return await handler(call)
            except ValueError as err:
                raise ServiceValidationError(str(err)) from err
            except WibiAuthenticationError as err:
                entry.async_start_reauth(hass)
                raise HomeAssistantError("WiBi authentication expired") from err
            except WibiError as err:
                raise HomeAssistantError(str(err)) from err

        hass.services.async_register(
            DOMAIN,
            name,
            checked,
            schema=vol.Schema(fields),
            supports_response=supports_response,
        )
        entry.async_on_unload(lambda: hass.services.async_remove(DOMAIN, name))

    register("get_doctor_visit", context, scope_fields, SupportsResponse.ONLY)
    register(
        "set_notice_parent_name",
        save_name,
        {vol.Required("name"): vol.All(cv.string, vol.Length(max=100))},
        SupportsResponse.OPTIONAL,
    )
    register(
        "translate_doctor_visit",
        translate,
        {
            vol.Required("template"): cv.string,
            vol.Optional("kind"): vol.In(NOTICES),
            vol.Optional("time"): vol.In((*TIME_SLOTS, "unknown")),
            vol.Optional("day"): cv.string,
        },
        SupportsResponse.ONLY,
    )
    register(
        "set_school_free_days",
        set_school_free,
        {
            vol.Required("dates"): vol.All(cv.ensure_list, [cv.string]),
            vol.Optional("note", default=""): cv.string,
            vol.Optional("school_free", default=True): cv.boolean,
        },
        SupportsResponse.OPTIONAL,
    )
    for kind, notice in NOTICES.items():
        time_schema = {}
        if notice.time_required:
            time_schema = {vol.Required(notice.time_field): cv.string}
        elif notice.time_field:
            time_schema = {
                vol.Optional(notice.time_field, default="unknown"): cv.string
            }
        register(
            f"send_{kind}",
            partial(send, notice),
            {
                **scope_fields,
                **time_schema,
                vol.Optional("day"): cv.string,
                vol.Optional("template"): cv.string,
                vol.Optional("teacher_ids"): [cv.string],
                vol.Optional("expected_message"): cv.string,
            },
            SupportsResponse.OPTIONAL,
        )
