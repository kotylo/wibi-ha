"""Exercise the parent composer actions with isolated WiBi and HA services."""

import asyncio
from datetime import datetime
from importlib import import_module
import json
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch


def load_actions():
    package = "wibi_test_doctor"
    names = (
        package,
        package + ".const",
        "homeassistant",
        "homeassistant.helpers",
        "homeassistant.helpers.config_validation",
        "homeassistant.core",
        "homeassistant.exceptions",
        "homeassistant.util",
    )
    modules = {name: ModuleType(name) for name in names}
    modules[package].__path__ = [
        str(Path(__file__).parents[1] / "custom_components/wibi")
    ]
    constants = modules[package + ".const"]
    for key in (
        "API_BASE_URL",
        "API_VERSION",
        "API_VERSION_HEADER",
        "APPLICATION_TYPE",
        "AUTH_HEADER",
        "SSO_CALLBACK_HOST",
        "SSO_CALLBACK_PATH",
        "DOMAIN",
    ):
        setattr(constants, key, "Wibi" if key == "APPLICATION_TYPE" else "wibi")
    modules["homeassistant.helpers.config_validation"].string = str
    modules["homeassistant.helpers.config_validation"].ensure_list = lambda value: (
        value if isinstance(value, list) else [value]
    )
    modules["homeassistant.helpers.config_validation"].boolean = bool
    modules["homeassistant.util"].dt = SimpleNamespace(
        now=lambda: datetime(2030, 5, 16, 9)
    )
    modules["homeassistant.core"].ServiceCall = object
    modules["homeassistant.core"].SupportsResponse = SimpleNamespace(
        ONLY="only", OPTIONAL="optional"
    )
    modules["homeassistant.exceptions"].HomeAssistantError = RuntimeError
    modules["homeassistant.exceptions"].ServiceValidationError = ValueError
    with patch.dict(sys.modules, modules):
        return (
            import_module(package + ".doctor_services"),
            import_module(package + ".notice_templates"),
        )


actions, templates = load_actions()


class DoctorVisitFixture:
    script_response_path = "result.text"
    notice_settings = {}

    def setUp(self):
        pupil = dict(
            id="a",
            itemType="Pupil",
            name="Casey Example",
            schoolClassId="class-a",
            schoolId="school",
            isActive=True,
        )
        self.inventory = [pupil, dict(pupil, isActive=False, id="old")]
        self.client = SimpleNamespace(
            user={"actorType": "Parent"},
            async_get_inventory=AsyncMock(return_value=self.inventory),
            async_get_class_teachers=AsyncMock(
                return_value=[
                    dict(teacherId="t1", firstName="First"),
                    dict(teacherId="t2", lastName="Second"),
                    dict(teacherId="former", firstName="Former", isActive=False),
                    dict(teacherId="hidden", teacherRole="CoTeacherHidden"),
                ]
            ),
            async_send_parent_message=AsyncMock(return_value="sent-id"),
        )
        self.registry = Mock()
        self.registry.async_call = AsyncMock()
        self.entry = Mock(
            data={},
            options={
                "llm_script": "script.translate",
                "response_path": self.script_response_path,
                **self.notice_settings,
            },
        )
        self.entry.runtime_data.client = self.client
        self.context = SimpleNamespace(user_id="one")

        def update(entry, *, data):
            entry.data = data

        self.clock = self.enterContext(
            patch.object(actions, "timestamp", return_value=10_000)
        )
        self.get_user = AsyncMock(return_value=None)
        actions.async_register_doctor_services(
            SimpleNamespace(
                services=self.registry,
                auth=SimpleNamespace(async_get_user=self.get_user),
                config_entries=SimpleNamespace(async_update_entry=update),
            ),
            self.entry,
        )
        self.handlers = {
            c.args[1]: (c.args[2], c.kwargs["schema"])
            for c in self.registry.async_register.call_args_list
        }

    async def call(self, name, *, service_kind="doctor_visit", **data):
        handler, schema = self.handlers[name + "_" + service_kind]
        return await handler(SimpleNamespace(data=schema(data), context=self.context))


class DoctorVisitTests(DoctorVisitFixture, unittest.IsolatedAsyncioTestCase):
    async def test_single_child_defaults_and_explicit_subset(self):
        preview = await self.call("get")
        self.assertEqual(preview["pupil"]["name"], "Casey Example")
        self.assertEqual(preview["pupil"]["first_name"], "Casey")
        self.assertEqual([t["id"] for t in preview["teachers"]], ["t1", "t2"])
        wording = "{child_name} kommt um {arrival_time} Uhr."
        await self.call("send", arrival_time="09:30:00", template=wording)
        sent = self.client.async_send_parent_message.await_args.kwargs
        self.assertIn("Casey", sent["body"])
        self.assertIn("09:30 Uhr", sent["body"])
        self.assertEqual(sent["teacher_ids"], ["t1", "t2"])
        self.assertTrue(sent["all_selected"])
        self.clock.return_value += 59
        with self.assertRaisesRegex(ValueError, "Wait 1 second"):
            await self.call("send", service_kind="late_pickup")
        self.clock.return_value += 1
        response = await self.call(
            "send",
            arrival_time="09:30",
            teacher_ids=["t2"],
            expected_message=sent["body"],
            template=wording,
        )
        self.assertEqual(response, {"message_id": "sent-id", "teacher_ids": ["t2"]})

    async def test_multiple_children_require_selection_and_load_only_their_class(self):
        self.inventory.append(
            dict(self.inventory[0], id="b", name="Riley", schoolClassId="class-b")
        )
        self.assertIsNone((await self.call("get"))["pupil"])
        self.client.async_get_class_teachers.assert_not_awaited()
        with self.assertRaises(ValueError):
            await self.call("send", arrival_time="10:00")
        with self.assertRaises(ValueError):
            await self.call("send", class_id="class-b", arrival_time="10:00")
        await self.call("send", pupil_id="b", arrival_time="10:00")
        self.client.async_get_class_teachers.assert_awaited_once_with("class-b")
        self.assertIn(
            "Riley", self.client.async_send_parent_message.await_args.kwargs["body"]
        )

    async def school_free(self, **data):
        handler, schema = self.handlers["set_school_free_days"]
        return await handler(SimpleNamespace(data=schema(data), context=self.context))

    async def test_school_free_days_are_remembered_and_block_notices(self):
        saved = await self.school_free(
            dates=["2030-05-21", "2030-05-20"], note="Reminder: schulfrei"
        )
        self.assertEqual(
            saved["school_free_days"],
            [
                {"date": "2030-05-20", "note": "Reminder: schulfrei"},
                {"date": "2030-05-21", "note": "Reminder: schulfrei"},
            ],
        )
        days = {d["date"]: d for d in (await self.call("get"))["days"]}
        self.assertTrue(days["2030-05-20"]["school_free"])
        self.assertEqual(days["2030-05-20"]["note"], "Reminder: schulfrei")
        self.assertNotIn("school_free", days["2030-05-22"])
        with self.assertRaisesRegex(ValueError, "no school"):
            await self.call("send", arrival_time="10:00", day="2030-05-20")
        self.client.async_send_parent_message.assert_not_awaited()
        await self.school_free(dates="2030-05-20", school_free=False)
        days = {d["date"]: d for d in (await self.call("get"))["days"]}
        self.assertNotIn("school_free", days["2030-05-20"])
        self.assertTrue(days["2030-05-21"]["school_free"])
        await self.call("send", arrival_time="10:00", day="2030-05-20")
        self.client.async_send_parent_message.assert_awaited_once()

    async def test_school_free_days_reject_bad_or_past_dates(self):
        for dates in (["20.05.2030"], ["2030-05-15"], ["2031-06-01"]):
            with self.subTest(dates=dates), self.assertRaises(ValueError):
                await self.school_free(dates=dates)
        self.assertNotIn("school_free_days", self.entry.data)

    async def test_invalid_inputs_never_create_a_message(self):
        for change in (
            {"arrival_time": "25:30"},
            {"arrival_time": "07:30"},
            {"arrival_time": "18:00"},
            {"arrival_time": "12:15"},
            {"arrival_time": "09:30:42"},
            {"arrival_time": "unknown", "template": "{child_name} um {arrival_time}"},
            {"pupil_id": "old"},
            {"class_id": "class-b"},
            {"teacher_ids": []},
            {"teacher_ids": ["former"]},
            {"template": "missing fields"},
            {"expected_message": "outdated"},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                await self.call("send", **{"arrival_time": "10:00", **change})
        self.client.async_send_parent_message.assert_not_awaited()

    async def test_date_variations_and_half_hour_slots(self):
        context = await self.call("get")
        self.assertEqual(
            context["time_slots"],
            [
                f"{minutes // 60:02d}:{minutes % 60:02d}"
                for minutes in range(480, 1051, 30)
            ],
        )
        for kind, field, subject in (
            ("doctor_visit", "arrival_time", "Arzttermin"),
            ("late_pickup", "pickup_time", "Verspätete Abholung"),
        ):
            notice = context["notices"][kind]
            for time in ("08:00", "17:30", "unknown"):
                for dated in (False, True):
                    self.clock.return_value += 60
                    key = ("date_" if dated else "") + (
                        "unknown" if time == "unknown" else "timed"
                    )
                    template = notice[key].format(
                        header=context["letter"]["header"],
                        footer=context["letter"]["footer"],
                        child_name="{child_name}",
                        day="{day}",
                        **{field: "{" + field + "}"},
                    )
                    expected = template.format(
                        child_name="Casey", day="Freitag, 17.05.", **{field: time}
                    )
                    await self.call(
                        "send",
                        service_kind=kind,
                        expected_message=expected,
                        template=template,
                        day="2030-05-17" if dated else "2030-05-16",
                        teacher_ids=["t2"],
                        **{field: time},
                    )
                    payload = self.client.async_send_parent_message.await_args.kwargs
                    self.assertEqual(payload["topic"], subject)
                    self.assertEqual(payload["body"], expected)
                    self.assertEqual(payload["teacher_ids"], ["t2"])
                    if time == "unknown":
                        self.assertNotIn("Uhr", expected)
                        self.assertIn("später", expected)
                    else:
                        self.assertIn(time, expected)

    async def test_sick_notice_says_today_tomorrow_or_the_day(self):
        notice = (await self.call("get"))["notices"]["sick_day"]
        self.assertIsNone(notice["time_field"])
        self.assertEqual(
            set(notice) - {"topic", "time_field", "time_required"},
            {"unknown", "tomorrow_unknown", "date_unknown"},
        )
        for day, wording in (
            ("2030-05-16", "heute"),
            ("2030-05-17", "morgen"),
            ("2030-05-20", "am Montag, 20.05."),
        ):
            self.clock.return_value += 60
            await self.call("send", service_kind="sick_day", day=day)
            payload = self.client.async_send_parent_message.await_args.kwargs
            self.assertEqual(payload["topic"], "Krankmeldung")
            self.assertIn(
                f"Casey ist krank und kann {wording} leider nicht in die Schule kommen.",
                payload["body"],
            )
        self.clock.return_value += 60
        with self.assertRaisesRegex(ValueError, r"Missing \{day\}"):
            await self.call(
                "send",
                service_kind="sick_day",
                day="2030-05-21",
                template=notice["tomorrow_unknown"],
            )

    async def test_early_pickup_requires_a_time(self):
        notice = (await self.call("get"))["notices"]["early_pickup"]
        self.assertTrue(notice["time_required"])
        self.assertEqual(
            set(notice) - {"topic", "time_field", "time_required"},
            {"timed", "date_timed"},
        )
        for data in ({}, {"pickup_time": "unknown"}, {"pickup_time": ""}):
            for extra in ({}, {"template": "{child_name} früher."}):
                with self.subTest(data=data, extra=extra), self.assertRaises(
                    (ValueError, actions.vol.Invalid)
                ):
                    await self.call(
                        "send", service_kind="early_pickup", **data, **extra
                    )
        self.client.async_send_parent_message.assert_not_awaited()
        for day, wording in (
            ("2030-05-16", "heute"),
            ("2030-05-17", "am Freitag, 17.05."),
        ):
            self.clock.return_value += 60
            await self.call(
                "send", service_kind="early_pickup", pickup_time="13:30", day=day
            )
            payload = self.client.async_send_parent_message.await_args.kwargs
            self.assertEqual(payload["topic"], "Frühere Abholung")
            self.assertIn(
                f"ich möchte Casey {wording} bereits um 13:30 Uhr abholen.",
                payload["body"],
            )

    async def test_early_pickup_translation_requires_a_time(self):
        valid = dict(
            kind="early_pickup",
            time="13:30",
            day="2030-05-16",
            header="Hallo,",
            footer="Danke!",
            template="{header}\n\nich hole {child_name} schon um {pickup_time} Uhr ab.\n\n{footer}",
        )
        self.registry.async_call.return_value = {"result": {"text": valid}}
        result = await self.call(
            "translate", template="заберу раніше о 13:30", kind="late_pickup"
        )
        self.assertEqual((result["kind"], result["time"]), ("early_pickup", "13:30"))
        untimed = valid["template"].replace("um {pickup_time} Uhr", "früher")
        self.registry.async_call.return_value = {
            "result": {"text": {**valid, "time": "unknown", "template": untimed}}
        }
        with self.assertRaisesRegex(ValueError, "early pickup needs a time"):
            await self.call("translate", template="заберу раніше", kind="early_pickup")

    async def test_sick_notice_blocks_that_day_for_the_child(self):
        await self.call("send", service_kind="sick_day", day="2030-05-17")
        self.assertEqual(self.entry.data["sick_days"], {"2030-05-17": ["a"]})
        days = {d["date"]: d for d in (await self.call("get"))["days"]}
        self.assertTrue(days["2030-05-17"]["sick"])
        self.assertNotIn("sick", days["2030-05-16"])
        for kind in ("doctor_visit", "sick_day"):
            self.clock.return_value += 60
            with self.assertRaisesRegex(ValueError, "already reported sick"):
                await self.call("send", service_kind=kind, day="2030-05-17")
        self.client.async_send_parent_message.assert_awaited_once()
        self.clock.return_value += 60
        await self.call("send", service_kind="sick_day")
        self.assertEqual(
            self.entry.data["sick_days"],
            {"2030-05-16": ["a"], "2030-05-17": ["a"]},
        )
        self.clock.return_value += 60
        with self.assertRaisesRegex(ValueError, "already reported sick today"):
            await self.call("send", arrival_time="10:00")

    async def test_sick_translation_has_no_time(self):
        valid = dict(
            kind="sick_day",
            time="unknown",
            day="2030-05-17",
            header="Hallo,",
            footer="Danke!",
            template="{header}\n\n{child_name} ist am {day} krank.\n\n{footer}",
        )
        self.registry.async_call.return_value = {"result": {"text": valid}}
        result = await self.call("translate", template="завтра хворий", kind="sick_day")
        self.assertEqual((result["kind"], result["day"]), ("sick_day", "2030-05-17"))
        self.registry.async_call.return_value = {
            "result": {"text": {**valid, "time": "09:00"}}
        }
        with self.assertRaisesRegex(ValueError, "unsupported notice type or time"):
            await self.call("translate", template="завтра хворий", kind="sick_day")

    async def test_picker_covers_a_month_and_accepts_later_weeks(self):
        days = (await self.call("get"))["days"]
        self.assertEqual(len(days), 31)
        self.assertEqual(days[0]["date"], "2030-05-16")
        self.assertEqual(days[-1]["date"], "2030-06-15")
        template = "{child_name} am {day}."
        await self.call(
            "send",
            template=template,
            expected_message="Casey am Montag, 10.06..",
            day="2030-06-10",
            teacher_ids=["t2"],
        )
        payload = self.client.async_send_parent_message.await_args.kwargs
        self.assertEqual(payload["body"], "Casey am Montag, 10.06..")

    async def test_names_follow_authenticated_user(self):
        for user, name in (("one", "Taylor"), ("two", "Morgan")):
            self.context.user_id = user
            self.assertEqual((await self.call("get"))["parent_name"], "")
            handler, schema = self.handlers["set_notice_parent_name"]
            await handler(
                SimpleNamespace(data=schema({"name": name}), context=self.context)
            )
        self.context.user_id = "one"
        self.assertEqual((await self.call("get"))["parent_name"], "Taylor")
        await self.call("send", template="Für {child_name}\n{name}")
        self.assertEqual(
            self.client.async_send_parent_message.await_args.kwargs["body"],
            "Für Casey\nTaylor",
        )

    async def test_profile_name_is_default_and_clearing_override_restores_it(self):
        self.get_user.return_value = SimpleNamespace(
            name="Taylor", system_generated=False
        )
        self.assertEqual((await self.call("get"))["parent_name"], "Taylor")
        self.get_user.assert_awaited_with(self.context.user_id)
        handler, schema = self.handlers["set_notice_parent_name"]
        for override, expected in (("Someone", "Someone"), ("", "Taylor")):
            result = await handler(
                SimpleNamespace(data=schema({"name": override}), context=self.context)
            )
            self.assertEqual(result["name"], expected)
            self.assertEqual((await self.call("get"))["parent_name"], expected)
        await self.call(
            "send", template="{child_name}\n{name}", expected_message="Casey\nTaylor"
        )
        self.context.user_id = None
        self.assertEqual((await self.call("get"))["parent_name"], "")

    async def test_overlapping_notices_only_send_once(self):
        started, finish = asyncio.Event(), asyncio.Event()

        async def deliver(**_):
            started.set()
            await finish.wait()
            return "sent"

        self.client.async_send_parent_message.side_effect = deliver
        first = asyncio.create_task(self.call("send"))
        await started.wait()
        try:
            with self.assertRaisesRegex(ValueError, "already being sent"):
                await self.call("send", service_kind="late_pickup")
        finally:
            finish.set()
            await first
        self.client.async_send_parent_message.assert_awaited_once()

    async def test_dates_and_duplicate_placeholders(self):
        for data in (
            {"day": "2030-05-18"},
            {"day": "2030-06-17"},
            {"day": "2030-05-15"},
            {"day": "2030-05-17", "template": "{child_name}"},
            {"template": "{child_name} {child_name}"},
            {"template": "{child_name} {name}"},
        ):
            with self.subTest(data=data), self.assertRaises(ValueError):
                await self.call("send", **data)
        self.client.async_send_parent_message.assert_not_awaited()

    async def test_explicit_today_can_render_the_day_placeholder(self):
        await self.call(
            "send",
            service_kind="late_pickup",
            day="2030-05-16",
            pickup_time="13:30",
            template="Ich hole {child_name} am {day} um {pickup_time} Uhr ab.",
            expected_message="Ich hole Casey am Donnerstag, 16.05. um 13:30 Uhr ab.",
        )
        self.client.async_send_parent_message.assert_awaited_once()

    async def test_translation_preserves_variant_placeholders(self):
        for draft, wrong in [
            (
                "I will collect {child_name} at {pickup_time}.",
                "{child_name} um {arrival_time}",
            ),
            ("{child_name} will arrive later.", "{child_name} um {arrival_time}"),
        ]:
            self.registry.async_call.return_value = {"result": {"text": draft}}
            self.assertEqual(
                (await self.call("translate", template=draft))["template"], draft
            )
            self.registry.async_call.return_value = {"result": {"text": wrong}}
            with self.assertRaises(ValueError):
                await self.call("translate", template=draft)

    async def test_translation_expands_only_letter_placeholders(self):
        draft = "{header}\n\n{child_name} comes on {day}.\n\n{footer}"
        translated = "Hallo,\n\nam {day} kommt {child_name}.\n\nVielen Dank!"
        for invalid in (draft, translated + " {day}", translated + "\n{name}"):
            self.registry.async_call.return_value = {"result": {"text": invalid}}
            with self.assertRaises(ValueError):
                await self.call("translate", template=draft)
        self.entry.data["parent_names"] = {"one": "Morgan"}
        signed = translated + "\n{name}"
        self.registry.async_call.return_value = {"result": {"text": signed}}
        self.assertEqual(
            (await self.call("translate", template=draft))["template"], signed
        )

    async def test_free_text_translation_infers_pickup_and_time(self):
        draft = "я можу забрати сьогодні о 16:30"
        self.entry.data["parent_names"] = {"one": "Morgan"}
        suggested = {
            "kind": "late_pickup",
            "time": "16:30",
            "header": "Guten Morgen,",
            "footer": "Vielen Dank!",
            "template": "{header}\n\nich kann {child_name} heute um {pickup_time} Uhr abholen.\n\n{footer}\n{name}",
        }
        for value in (
            suggested,
            json.dumps(suggested),
            "```json\n" + json.dumps(suggested) + "\n```",
        ):
            self.registry.async_call.return_value = {"result": {"text": value}}
            result = await self.call(
                "translate",
                template=draft,
                kind="doctor_visit",
                time="unknown",
                day="2030-05-16",
            )
            self.assertEqual(result["kind"], "late_pickup")
            self.assertEqual(result["time"], "16:30")
            # Built-in greetings and closings stay placeholders for the card to fill.
            self.assertEqual(result["template"], suggested["template"])
        prompt = self.registry.async_call.await_args.args[2]["prompt"]
        for fragment in (
            draft,
            "Arzttermin",
            "unknown",
            "2030-05-16",
            "{child_name}",
            "{pickup_time}",
            "{arrival_time}",
            "{day}",
            "{name}",
            "German",
        ):
            self.assertIn(fragment, prompt)
        self.client.async_send_parent_message.assert_not_awaited()

    async def test_free_text_response_must_match_resolved_variant(self):
        request = dict(template="Pickup tomorrow", time="10:00", day="2030-05-16")
        valid = dict(
            kind="late_pickup",
            time="unknown",
            day="2030-05-17",
            header="Hallo,",
            footer="Danke!",
            template="{header}\n\nich hole {child_name} am {day} später ab.\n\n{footer}",
        )
        for change in (
            {"kind": "other"},
            {"time": "15:15"},
            {"time": "15:00"},
            {"day": "2030-05-18"},
            {"day": "2030-06-17"},
            {"day": None},
            {"template": "{child_name} {header} {footer}"},
            {"template": valid["template"] + " {name}"},
            {"footer": "Danke {child_name}"},
            {"header": None},
        ):
            self.registry.async_call.return_value = {
                "result": {"text": {**valid, **change}}
            }
            with self.subTest(change=change), self.assertRaises(ValueError):
                await self.call("translate", **request, kind="doctor_visit")
        self.registry.async_call.return_value = {"result": {"text": valid}}
        result = await self.call("translate", **request, kind="doctor_visit")
        self.assertEqual(result["time"], "unknown")
        self.assertEqual(result["day"], "2030-05-17")
        self.assertIn("{day}", result["template"])
        prompt = self.registry.async_call.await_args.args[2]["prompt"]
        self.assertIn('"2030-05-17": "Freitag, 17.05."', prompt)
        self.assertNotIn("2030-05-18", prompt)
        today = {
            **valid,
            "day": "2030-05-16",
            "template": valid["template"].replace("am {day}", "heute"),
        }
        self.registry.async_call.return_value = {"result": {"text": today}}
        result = await self.call(
            "translate", template="Pickup today", kind="late_pickup", day="2030-05-17"
        )
        self.assertEqual(result["day"], "2030-05-16")
        self.assertNotIn("{day}", result["template"])

    async def test_free_text_translation_retries_bad_placeholders_once(self):
        source = "у вт заберу в 13:30"
        valid = dict(
            kind="late_pickup",
            time="13:30",
            day="2030-05-21",
            header="",
            footer="Danke!",
            template="{header}\n\nich hole {child_name} am {day} um {pickup_time} Uhr ab.\n\n{footer}",
        )
        invalid = {
            **valid,
            "template": valid["template"]
            .replace("am {day} ", "")
            .replace("{pickup_time}", "{pickup_time} {pickup_time}"),
        }
        bad_response = {"result": {"text": invalid}}
        self.registry.async_call.side_effect = [
            bad_response,
            {
                "result": {
                    "text": {
                        **valid,
                        "template": valid["template"].removeprefix("{header}"),
                    }
                }
            },
        ]
        result = await self.call("translate", template=source, kind="doctor_visit")
        self.assertEqual(self.registry.async_call.await_count, 2)
        retry = self.registry.async_call.await_args.args[2]["prompt"]
        self.assertIn("Missing {day}.", retry)
        self.assertIn("Repeated {pickup_time}.", retry)
        self.assertIn(source, retry)
        self.assertEqual(result["day"], "2030-05-21")
        self.assertTrue(result["template"].startswith("{header}\n"))

        self.registry.async_call.reset_mock()
        self.registry.async_call.side_effect = [bad_response, bad_response]
        with self.assertRaisesRegex(ValueError, r"Repeated \{pickup_time\}"):
            await self.call("translate", template=source, kind="doctor_visit")
        self.assertEqual(self.registry.async_call.await_count, 2)

    async def test_free_text_translation_accepts_signed_and_rendered_closings(self):
        self.entry.data["parent_names"] = {"one": "Morgan"}
        body = "ich hole {child_name} um {pickup_time} Uhr ab."
        rendered = f"Hallo,\n\n{body}\n\nViele Grüße\n{{name}}"
        expected = f"{{header}}\n\n{body}\n\n{{footer}}\n{{name}}"
        for template, footer in (
            (f"{{header}}\n\n{body}\n\n{{footer}}", "Viele Grüße\n{name}"),
            (f"{{header}}\n\n{body}\n\n{{footer}}\n{{name}}", "Viele Grüße\n{name}"),
            (rendered, "Viele Grüße"),
            (rendered.replace("\n{name}", "\n\n{name}"), "Viele Grüße"),
        ):
            with self.subTest(template=template, footer=footer):
                self.registry.async_call.return_value = {
                    "result": {
                        "text": {
                            "kind": "late_pickup",
                            "time": "15:00",
                            "template": template,
                            "header": "Hallo,",
                            "footer": footer,
                        }
                    },
                }
                result = await self.call(
                    "translate", template="Pickup at 15", kind="doctor_visit"
                )
                self.assertEqual(result["template"], expected)

        self.entry.data.clear()
        self.registry.async_call.return_value["result"]["text"]["footer"] += "\n{name}"
        with self.assertRaisesRegex(ValueError, "unavailable parent signature"):
            await self.call("translate", template="Pickup at 15", kind="doctor_visit")

    async def test_free_text_translation_supplies_empty_german_letter_parts(self):
        self.entry.data["parent_names"] = {"one": "Morgan"}
        body = "ich hole {child_name} am {day} um {pickup_time} Uhr ab."
        for template in (
            f"{{header}}\n\n{body}\n\n{{footer}}\n{{name}}",
            f"{body}\n\n{{name}}",
        ):
            with self.subTest(template=template):
                self.registry.async_call.return_value = {
                    "result": {
                        "text": dict(
                            kind="late_pickup",
                            time="15:00",
                            day="2030-05-17",
                            template=template,
                            header="",
                            footer="",
                        )
                    }
                }
                result = await self.call(
                    "translate", template="Pickup tomorrow at 15", kind="doctor_visit"
                )
                self.assertEqual(
                    result["template"], f"{{header}}\n\n{body}\n\n{{footer}}\n{{name}}"
                )

    def test_saved_templates_keep_custom_wording(self):
        custom = "Hallo,\n\n{child_name} kommt später."
        original = "Liebes Klassenteam,\n\nIch kann {child_name} heute erst um {pickup_time} Uhr abholen.\n\nVielen Dank für Ihr Verständnis!"
        options = actions.notice_options(
            {"doctor_unknown_template": custom, "pickup_template": original}
        )
        self.assertEqual(options["doctor_unknown_template"], custom)
        self.assertTrue(options["pickup_template"].startswith("{header}\n\nich kann"))

    async def test_translate_script_contract_and_errors(self):
        source = "{child_name} arrives at {arrival_time}."
        translated = "{child_name} kommt um {arrival_time}."
        self.registry.async_call.return_value = {"result": {"text": translated}}
        self.assertEqual(
            await self.call("translate", template=source), {"template": translated}
        )
        script_call = self.registry.async_call.await_args
        self.assertEqual(script_call.args[:2], ("script", "translate"))
        self.assertIn(source, script_call.args[2]["prompt"])
        self.assertEqual(
            script_call.kwargs,
            dict(blocking=True, return_response=True, context=self.context),
        )
        self.assertIn("09:00", script_call.args[2]["prompt"])
        self.assertIn("lowercase", script_call.args[2]["prompt"])
        for response in (
            {"data": "", "error": "All enabled AI providers failed"},
            {"result": {"text": "Lost placeholders"}},
            {},
        ):
            self.registry.async_call.return_value = response
            with self.assertRaises(ValueError):
                await self.call("translate", template=source)
        self.client.async_send_parent_message.assert_not_awaited()


class LetterSettingsTests(unittest.TestCase):
    def test_greeting_groups_follow_local_time_and_fall_back(self):
        options = templates.notice_options(
            {
                "header_morning": ["Morgen I,", "Morgen II,"],
                "header_day": ["Tag,"],
                "header_evening": ["Abend,"],
                "header_other": ["Hallo zusammen,"],
            }
        )
        with patch.object(
            templates.random, "choice", side_effect=lambda entries: entries[-1]
        ):
            for hour, expected in (
                (10, "Morgen II,"),
                (11, "Tag,"),
                (16, "Tag,"),
                (17, "Abend,"),
            ):
                with self.subTest(hour=hour):
                    self.assertEqual(
                        templates.letter_parts(options, hour, False, prefer_timed=True)[
                            "header"
                        ],
                        expected,
                    )
            self.assertEqual(
                templates.letter_parts(options, 17, False)["header"], "Hallo zusammen,"
            )
            options["header_evening"] = []
            self.assertEqual(
                templates.letter_parts(options, 17, False, prefer_timed=True)["header"],
                "Hallo zusammen,",
            )
            options["header_other"] = []
            self.assertEqual(
                templates.letter_parts(options, 17, False)["header"], "Guten Abend,"
            )

    def test_cleaning_greeting_and_closing_lists(self):
        self.assertEqual(
            templates.letter_entries([" Hi, ", "", "Hi,"], footer=False), ["Hi,"]
        )
        self.assertEqual(
            templates.letter_entries([" Grüße {name} "], footer=True), ["Grüße {name}"]
        )
        for entry, footer in (
            ("{name}", True),
            ("{name}, Grüße", True),
            ("Grüße {name} {name}", True),
            ("Hi {name}", False),
            ("Danke {footer}", True),
        ):
            with self.subTest(entry=entry, footer=footer), self.assertRaises(
                ValueError
            ):
                templates.letter_entries([entry], footer=footer)


class ConfiguredLetterActionTests(DoctorVisitFixture, unittest.IsolatedAsyncioTestCase):
    notice_settings = {
        "header_morning": ["Guten Morgen, liebes Team!"],
        "header_other": [],
        "footers": ["Herzliche Grüße {name}"],
    }

    async def test_configured_wording_in_composer_and_delivery(self):
        context = await self.call("get")
        self.assertEqual(
            context["letter"],
            {"header": "Guten Morgen, liebes Team!", "footer": "Herzliche Grüße"},
        )
        self.entry.data["parent_names"] = {"one": "Morgan"}
        context = await self.call("get")
        self.assertEqual(context["letter"]["footer"], "Herzliche Grüße\n{name}")
        self.assertEqual(
            context["letter_choices"],
            {
                "headers": ["Guten Morgen, liebes Team!"],
                "footers": ["Herzliche Grüße\n{name}"],
            },
        )
        await self.call("send", service_kind="late_pickup", pickup_time="15:00")
        body = self.client.async_send_parent_message.await_args.kwargs["body"]
        self.assertTrue(body.startswith("Guten Morgen, liebes Team!\n"))
        self.assertTrue(body.endswith("Herzliche Grüße\nMorgan"))

    async def test_configured_wording_in_german_translation(self):
        self.entry.data["parent_names"] = {"one": "Morgan"}
        letter = {
            "kind": "late_pickup",
            "time": "15:00",
            "header": "",
            "footer": "",
            "template": "{header}\n\nich hole {child_name} um {pickup_time} Uhr ab.\n\n{footer}\n{name}",
        }
        for parts, expected_header, expected_footer in (
            # Supplied and configured wording stays a placeholder the card fills.
            ({}, "{header}", "{footer}"),
            ({"header": "Guten Morgen, liebes Team!"}, "{header}", "{footer}"),
            # Wording the parent wrote stays literal.
            (
                {"header": "Liebes Lehrteam,", "footer": "Danke für Ihre Hilfe!"},
                "Liebes Lehrteam,",
                "Danke für Ihre Hilfe!",
            ),
        ):
            with self.subTest(parts=parts):
                self.registry.async_call.return_value = {
                    "result": {"text": {**letter, **parts}}
                }
                result = await self.call(
                    "translate", kind="late_pickup", template="Pickup at 15"
                )
                self.assertTrue(result["template"].startswith(expected_header + "\n"))
                self.assertTrue(
                    result["template"].endswith(expected_footer + "\n{name}")
                )
                self.assertEqual(result["template"].count("{name}"), 1)
