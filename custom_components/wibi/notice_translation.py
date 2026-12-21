"""Prompt and response contract for free-text notices in the dashboard composer."""

from collections.abc import Mapping
import json
import re

from .notice_templates import NOTICES, TIME_SLOTS, validate_template


def compose_instructions(kind, time, day, today, weekdays, signed, default_parts):
    notice = NOTICES[kind]
    default_header = default_parts.get("header")
    greeting = (
        f'If the draft has no written greeting, return header as an empty string so the app can use "{default_header}". '
        "Keep {header} at the start of template even when header is empty. "
        if default_header
        else "If the draft has no greeting, choose one that suits the sender's local time. "
    )
    closing = (
        "If the draft has no written closing, return footer as an empty string so the app can use its configured closing. "
        "Keep {footer} in template even when footer is empty. "
        if default_parts
        else "If the draft has no closing, write a polite closing in footer. "
    )
    return (
        f"\nCurrent template: {kind} ({notice.topic}). Selected time: {time}. "
        f"Today: {today}. Selected school day: {day}.\n"
        "Compose a polite notice from the parent's draft, even if it has no placeholders. "
        "Use early_pickup when the parent will collect the child earlier or sooner than usual or planned. "
        "Use late_pickup for any other pickup, even if the child is implicit, but keep a selected early_pickup "
        "unless the draft says the pickup is later than planned. "
        "Use doctor_visit for an appointment or late school arrival. "
        "Use sick_day when the child is ill and will not come to school; sick_day always has time unknown. "
        "Use the selected kind when ambiguous. "
        "Preserve the draft's meaning. Use the selected template as picker context. "
        "Mention a doctor or a reason for the delay only if the parent gives one.\n"
        "A stated pickup or school arrival time overrides the dropdown. Use the school arrival time, "
        "not the time of a doctor's appointment. For an approximate time, keep the approximation in the wording "
        "(German: gegen or ungefähr) and set time to the stated slot. For a range, use the first supported slot "
        "within that range as the estimate. For example, 'після лікаря буде в школі близько 10-11' means "
        'time "10:00" and wording "gegen {arrival_time} Uhr". Omit the range endpoints from the wording. '
        "Use unknown for an explicitly unknown time without an estimate. If no time is stated, use the selected "
        "time for the same kind or unknown for a changed kind. "
        "early_pickup always needs a known time: if neither the draft nor the selected time gives one, "
        'return {"error":"a short request to add the pickup time"}. '
        f"Allowed times: unknown, {', '.join(TIME_SLOTS)}. Never round an exact time.\n"
        f"Selectable school dates (ISO date to weekday): {json.dumps(weekdays, ensure_ascii=False)}.\n"
        "A date stated in the draft overrides the selected day. Resolve dates, weekdays and relative "
        "expressions against Today in the sender's local calendar. Recognize weekday abbreviations such as "
        "Ukrainian 'вт' (Tuesday). A bare weekday means its next occurrence starting today. "
        "For a delay already in progress, use Today unless the draft gives a date. "
        "Otherwise keep the selected school day when the draft gives no date. Return the resulting ISO "
        "date in day. If the requested date is ambiguous, outside the selectable dates, or the time is unsupported, "
        'return {"error":"a short explanation for the parent"}.\n'
        "On success, return only a JSON object with string fields kind, time, day, template, header, footer.\n"
        "Choose kind, time and day first, then write the template for those choices. "
        "In the body of template, use {child_name} exactly once in place of the child's name, "
        "including names written in another alphabet. If the child is implicit, add {child_name}. "
        "Use exactly one {pickup_time} for a known pickup or {arrival_time} for a known school arrival. "
        "Use the time placeholder in place of any literal pickup or arrival time. "
        "Omit time placeholders for unknown time. Use {day} exactly once for any selected date, including Today "
        "(German: am {day}). Use it in place of dates and words such as today and tomorrow so the picker can change them. "
        "Check that each placeholder occurs at most once, with no literal copies of the child's name, date, or relevant time. "
        'The template string has this layout: "{header}\\n\\n[body]\\n\\n{footer}". '
        "Put translated greetings and closings in the header and footer fields. "
        "Use plain text with no placeholders or signature in either field. "
        "If the draft includes a greeting or closing, translate it into the corresponding field. "
        + greeting
        + closing
        + (
            "Append {name} on its own line after {footer} in template. "
            "If the draft already has a literal signature, put that signature on the line instead."
            if signed
            else "Keep any literal signature in the draft on its own line after {footer}. "
            "Omit {name} because no parent signature is configured."
        )
    )


def composed_notice(
    value, selected_day, today, weekdays, signed, default_parts, known_parts=None
):
    """Only advertise dropdown choices and wording that the send service accepts.

    A greeting or closing the app supplied, or one of the configured phrases, goes back
    into the template as {header} or {footer} so the card fills and re-rolls it.
    """
    known_parts = known_parts or {}
    if isinstance(value, str):
        text = value.strip()
        fence = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", text, re.I | re.S)
        try:
            value = json.loads(fence[1] if fence else text)
        except ValueError as err:
            raise ValueError(
                "The translation script returned invalid JSON. Translate again."
            ) from err
    if not isinstance(value, Mapping):
        raise ValueError("The translation script must return a JSON object.")
    if isinstance(value.get("error"), str) and value["error"].strip():
        raise ValueError(value["error"].strip())
    kind, time = value.get("kind"), value.get("time")
    if (
        not isinstance(kind, str)
        or kind not in NOTICES
        or time not in (*TIME_SLOTS, "unknown")
        or (time != "unknown" and not NOTICES[kind].time_field)
    ):
        raise ValueError("The translation returned an unsupported notice type or time.")
    if time == "unknown" and NOTICES[kind].time_required:
        raise ValueError(
            "An early pickup needs a time. Add the pickup time and translate again."
        )
    # Older script responses omit day and refer to the selected date.
    day = value.get("day", selected_day)
    if not isinstance(day, str) or day not in weekdays:
        raise ValueError(
            "The translation returned a date outside the selectable school days."
        )
    template = value.get("template")
    if not isinstance(template, str) or not template.strip():
        raise ValueError("The translation is missing its message template.")
    template = re.sub(r"\n\s*\{name\}$", "\n{name}", template.strip())
    validate_template(
        template,
        NOTICES[kind].time_field if time != "unknown" else None,
        day != today,
        allow_day=True,
    )
    signature_in_footer = False
    keep = {}
    for key in ("header", "footer"):
        token = "{" + key + "}"
        part = value.get(key)
        automatic = part == "" and key in default_parts
        if automatic:
            part = default_parts[key]
        part = part.strip() if isinstance(part, str) else ""
        if key == "footer" and part.endswith("{name}"):
            signature_in_footer = True
            part = part.removesuffix("{name}").rstrip()
        if not part or re.search(r"[{}]", part):
            raise ValueError(f"The translation is missing a valid {key}.")
        if automatic or part in known_parts.get(key, ()):
            keep[key] = part
        if token in template:
            template = template.replace(token, part)
        elif not _has_letter_part(template, key, part):
            if not automatic:
                raise ValueError(f"The translation is missing a valid {key}.")
            if key == "header":
                template = part + "\n\n" + template
            else:
                signature = "\n{name}" if template.endswith("\n{name}") else ""
                template = (
                    template.removesuffix(signature).rstrip()
                    + "\n\n"
                    + part
                    + signature
                )
    if signature_in_footer and "{name}" not in template:
        template += "\n{name}"
    if "header" in keep and template.startswith(keep["header"] + "\n"):
        template = "{header}" + template.removeprefix(keep["header"])
    body, separator, closing = template.rpartition("\n\n")
    if "footer" in keep and separator and (
        closing == keep["footer"] or closing.startswith(keep["footer"] + "\n")
    ):
        template = body + separator + "{footer}" + closing.removeprefix(keep["footer"])
    if "{name}" in template and not signed:
        raise ValueError("The translation included an unavailable parent signature.")
    return {"kind": kind, "time": time, "day": day, "template": template}


def _has_letter_part(template, key, part):
    """Accept a script that has already inserted the supplied greeting or closing."""
    if key == "header":
        return template.startswith(part + "\n")
    _, separator, closing = template.rpartition("\n\n")
    return bool(separator) and (closing == part or closing.startswith(part + "\n"))
