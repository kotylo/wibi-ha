"""Configurable school notices and their placeholders."""

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta
import random
import re


@dataclass(frozen=True)
class Notice:
    topic: str
    time_field: str | None
    prefix: str
    # Untimed notices can say "tomorrow" instead of naming the next day.
    tomorrow: bool = False
    # Once sent, the child is home that day and no further notice is sent for it.
    blocks_day: bool = False
    # There is no "time unknown" wording; the notice is only sent with a time.
    time_required: bool = False

    def option(self, timed: bool, dated: bool, tomorrow=False) -> str:
        return (
            self.prefix
            + ("_tomorrow" if tomorrow else "_date" if dated else "")
            + ("" if timed or not self.time_field else "_unknown")
            + "_template"
        )

    def variants(self):
        """Card variant keys mapped to (option, time field, needs {day})."""
        timings = (True, False) if self.time_field else (False,)
        if self.time_required:
            timings = (True,)
        days = [("", False, False), ("date_", True, False)]
        if self.tomorrow:
            days.append(("tomorrow_", False, True))
        return {
            prefix + ("timed" if timed else "unknown"): (
                self.option(timed, dated or tomorrow, tomorrow),
                self.time_field if timed else None,
                dated,
            )
            for prefix, dated, tomorrow in days
            for timed in timings
        }


NOTICES = {
    "doctor_visit": Notice("Arzttermin", "arrival_time", "doctor"),
    "late_pickup": Notice("Verspätete Abholung", "pickup_time", "pickup"),
    "early_pickup": Notice(
        "Frühere Abholung", "pickup_time", "early_pickup", time_required=True
    ),
    "sick_day": Notice("Krankmeldung", None, "sick", tomorrow=True, blocks_day=True),
}
TIME_SLOTS = tuple(
    f"{hour:02d}:{minute:02d}" for hour in range(8, 18) for minute in (0, 30)
)
TEMPLATE_FIELDS = {
    option: (time_field, dated)
    for notice in NOTICES.values()
    for option, time_field, dated in notice.variants().values()
}
LETTER_DEFAULTS = {
    "header_morning": ("Guten Morgen,",),
    "header_day": ("Guten Tag,",),
    "header_evening": ("Guten Abend,",),
    "header_other": ("Liebes Klassenteam,", "Hallo,", "Liebe Lehrerinnen und Lehrer,"),
    "footers": (
        "Vielen Dank!",
        "Vielen Dank für Ihr Verständnis!",
        "Mit freundlichen Grüßen {name}",
        "Viele Grüße {name}",
    ),
}


def _letter(sentence: str) -> str:
    return "{header}\n\n" + sentence + "\n\n{footer}"


DEFAULT_OPTIONS = {
    "doctor_template": _letter(
        "wegen eines Arzttermins kommt {child_name} um {arrival_time} Uhr in die Schule."
    ),
    "doctor_unknown_template": _letter(
        "{child_name} wird heute wegen eines Arzttermins später in die Schule kommen. Die genaue Ankunftszeit steht noch nicht fest."
    ),
    "doctor_date_template": _letter(
        "wegen eines Arzttermins kommt {child_name} am {day} um {arrival_time} Uhr in die Schule."
    ),
    "doctor_date_unknown_template": _letter(
        "wegen eines Arzttermins kommt {child_name} am {day} später in die Schule. Die genaue Ankunftszeit steht noch nicht fest."
    ),
    "pickup_template": _letter(
        "ich kann {child_name} heute erst um {pickup_time} Uhr abholen."
    ),
    "pickup_unknown_template": _letter(
        "ich werde {child_name} heute später als vereinbart abholen. Die genaue Abholzeit steht noch nicht fest."
    ),
    "pickup_date_template": _letter(
        "ich kann {child_name} am {day} erst um {pickup_time} Uhr abholen."
    ),
    "pickup_date_unknown_template": _letter(
        "ich werde {child_name} am {day} später als vereinbart abholen. Die genaue Abholzeit steht noch nicht fest."
    ),
    "early_pickup_template": _letter(
        "ich möchte {child_name} heute bereits um {pickup_time} Uhr abholen."
    ),
    "early_pickup_date_template": _letter(
        "ich möchte {child_name} am {day} bereits um {pickup_time} Uhr abholen."
    ),
    "sick_template": _letter(
        "{child_name} ist krank und kann heute leider nicht in die Schule kommen."
    ),
    "sick_tomorrow_template": _letter(
        "{child_name} ist krank und kann morgen leider nicht in die Schule kommen."
    ),
    "sick_date_template": _letter(
        "{child_name} ist krank und kann am {day} leider nicht in die Schule kommen."
    ),
    "source_language": "Auto-detect",
    "target_language": "German",
    "response_path": "data",
}
PLACEHOLDERS = re.compile(
    r"\{(child_name|arrival_time|pickup_time|day|header|footer|name)\}"
)
WEEKDAYS = (
    "Montag",
    "Dienstag",
    "Mittwoch",
    "Donnerstag",
    "Freitag",
    "Samstag",
    "Sonntag",
)


def notice_options(saved):
    """Upgrade exact copies of the original defaults, preserving custom wordings."""
    options = {
        **DEFAULT_OPTIONS,
        **{key: list(defaults) for key, defaults in LETTER_DEFAULTS.items()},
        **saved,
    }
    for key, (_, dated) in TEMPLATE_FIELDS.items():
        if dated:
            continue
        body = DEFAULT_OPTIONS[key].split("\n\n")[1]
        legacy = (
            "Liebes Klassenteam,\n\n"
            + body[:1].upper()
            + body[1:]
            + "\n\nVielen Dank für Ihr Verständnis!"
        )
        if options[key] == legacy:
            options[key] = DEFAULT_OPTIONS[key]
    return options


# The card shows the first week and reveals the rest of the month on swipe.
PICKER_DAYS = 31


def school_days(
    today: date,
    school_free: dict[str, str] | None = None,
    sick: set[str] | frozenset[str] = frozenset(),
):
    """Picker days; remembered school-free weekdays carry their note."""
    school_free = school_free or {}
    days = []
    for offset in range(PICKER_DAYS):
        day = today + timedelta(days=offset)
        entry = {
            "date": day.isoformat(),
            "label": f"{WEEKDAYS[day.weekday()]}, {day:%d.%m.}",
            "weekend": day.weekday() >= 5,
        }
        if entry["date"] in school_free and not entry["weekend"]:
            entry["school_free"] = True
            entry["note"] = school_free[entry["date"]]
        elif entry["date"] in sick and not entry["weekend"]:
            entry["sick"] = True
        days.append(entry)
    return days


def open_day(day: dict) -> bool:
    """A day a notice can be sent for: a school weekday the child is not reported sick."""
    return not day["weekend"] and not day.get("school_free") and not day.get("sick")


def letter_entries(entries: list[str], *, footer: bool) -> list[str]:
    """Clean list inputs and reserve {name} for the end of a closing."""
    clean = []
    for entry in entries:
        entry = entry.strip()
        if not entry:
            continue
        wording = entry.removesuffix("{name}").rstrip() if footer else entry
        if not wording or re.search(r"[{}]", wording):
            raise ValueError("Invalid greeting or closing placeholder.")
        clean.append(entry)
    return list(dict.fromkeys(clean))


def letter_choices(options, hour: int, signed: bool, *, prefer_timed=False):
    """All configured greetings and closings for the local time and available signature."""
    slot = (
        "header_morning"
        if hour < 11
        else "header_day"
        if hour < 17
        else "header_evening"
    )
    timed, other = options[slot], options["header_other"]
    headers = (timed or other) if prefer_timed else (timed + other)
    footers = options["footers"] or LETTER_DEFAULTS["footers"]
    if not signed:
        footers = [text for text in footers if not text.endswith("{name}")] or footers
    closings = []
    for footer in footers:
        if footer.endswith("{name}"):
            footer = footer.removesuffix("{name}").rstrip()
            if signed:
                footer += "\n{name}"
        closings.append(footer)
    return {
        "headers": list(headers or LETTER_DEFAULTS[slot]),
        "footers": list(dict.fromkeys(closings)),
    }


def known_letter_parts(options):
    """Every configured or built-in greeting and closing, without the signature."""
    headers = [
        text
        for key in ("header_morning", "header_day", "header_evening", "header_other")
        for text in (*options[key], *LETTER_DEFAULTS[key])
    ]
    footers = [
        text.removesuffix("{name}").rstrip()
        for text in (*options["footers"], *LETTER_DEFAULTS["footers"])
    ]
    return {"header": set(headers), "footer": set(footers)}


def letter_parts(options, hour: int, signed: bool, *, prefer_timed=False):
    """Choose configured wording for the local time and available signature."""
    choices = letter_choices(options, hour, signed, prefer_timed=prefer_timed)
    return {
        "header": random.choice(choices["headers"]),
        "footer": random.choice(choices["footers"]),
    }


class NoticePlaceholderError(ValueError):
    """The template's placeholders do not match the selected notice."""


def validate_template(
    template: str, time_field: str | None, dated=False, *, allow_day=False
) -> str:
    required = {"child_name"}
    if time_field:
        required.add(time_field)
    if dated:
        required.add("day")
    allowed = required | {"header", "footer", "name"}
    if allow_day:
        allowed.add("day")
    counts = Counter(PLACEHOLDERS.findall(template))
    issues = []
    for label, fields in (
        ("Missing", required - counts.keys()),
        ("Unexpected", counts.keys() - allowed),
        ("Repeated", {field for field, count in counts.items() if count > 1}),
    ):
        if fields:
            issues.append(
                label
                + " "
                + ", ".join("{" + field + "}" for field in sorted(fields))
                + "."
            )
    if re.search(r"[{}]", PLACEHOLDERS.sub("", template)):
        issues.append("The wording contains unrecognized braces or placeholders.")
    if issues:
        raise NoticePlaceholderError(
            "Check the placeholders for this wording. " + " ".join(issues)
        )
    return template


def render_message(template, child, time, time_field, day, parent, parts, *, dated):
    timed = time != "unknown"
    if timed:
        time = time.removesuffix(":00") if time.count(":") == 2 else time
        if time not in TIME_SLOTS:
            raise ValueError(
                "Choose a half-hour time from 08:00 to 17:30 or 'unknown'."
            )
    validate_template(
        template, time_field if timed else None, dated, allow_day=bool(day)
    )
    template = template.replace("{header}", parts["header"]).replace(
        "{footer}", parts["footer"]
    )
    if "{name}" in template and not parent:
        raise ValueError("Enter your parent name before sending a signed message.")
    fields = {"child_name": child, time_field: time, "day": day, "name": parent}
    return PLACEHOLDERS.sub(lambda m: fields[m[1]], template)


def script_value(response, path: str):
    value = response
    for key in path.split("."):
        value = value.get(key) if isinstance(value, Mapping) else None
    return value


def translation_text(value, path: str, draft: str, signed: bool) -> str:
    """Require all original data tokens once; envelope tokens must be translated."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"The translation script returned no text at '{path}'.")
    expected = set(PLACEHOLDERS.findall(draft)) - {"header", "footer"}
    fields = PLACEHOLDERS.findall(value)
    allowed = expected | ({"name"} if signed else set())
    if (
        not expected.issubset(fields)
        or set(fields) - allowed
        or len(set(fields)) != len(fields)
        or re.search(r"[{}]", PLACEHOLDERS.sub("", value))
    ):
        raise ValueError(
            "The translation changed the message placeholders. Translate again."
        )
    return value.strip()
