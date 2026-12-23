"""Run the message blueprint in an isolated Home Assistant core.

Needs a Python environment with `homeassistant` installed. All services are
simulated; nothing is sent and no real configuration is used.
"""

import asyncio
from datetime import timedelta
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest

from homeassistant import bootstrap, config as ha_config, config_entries, loader
from homeassistant.core import HomeAssistant, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util

ROOT = Path(__file__).parents[1]
PATH = "wibi/message_assistant.yaml"
REQUIRED = {"ai_task_entity": "ai_task.test", "telegram_chat": "notify.test"}
FULL = {
    **REQUIRED,
    "calendar": "calendar.test",
    "language": "Deutsch",
    "tts_entity": "tts.test",
    "speakers": ["media_player.test"],
    "forward_attachments": True,
    "extra_actions": [{"action": "test.extra", "data": {"text": "{{ summary }}"}}],
}
MESSAGE = {
    "id": "00000000-0000-4000-8000-000000000001",
    "topic": "Sport & <Spiel>",
    "content": "Schuhe",
    "sender": "Teacher",
    "scope_name": "2A",
    "is_owned": False,
    "changed": False,
}


def at(days, hour):
    value = dt_util.now() + timedelta(days=days)
    return value.replace(hour=hour, minute=0, second=0, microsecond=0).isoformat()


def forget_custom_components():
    """Import the integration from the next test's configuration folder."""
    for name in [name for name in sys.modules if name.startswith("custom_components")]:
        del sys.modules[name]


def event(event_id, title, days, hour, description=""):
    return {
        "event_id": event_id,
        "title": title,
        "start": at(days, hour),
        "end": at(days, hour + 1),
        "description": description,
        "all_day": False,
        "recurring": False,
    }


class MessageBlueprintTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.config = Path(directory.name)
        shutil.copytree(ROOT / "custom_components", self.config / "custom_components")
        sys.path.insert(0, directory.name)
        self.addCleanup(sys.path.remove, directory.name)
        self.addCleanup(forget_custom_components)
        (self.config / "configuration.yaml").write_text(
            "automation: !include automations.yaml\n", "utf-8"
        )
        self.calls = []
        self.press = "yes"
        self.ai_fails = False
        self.hass = hass = HomeAssistant(directory.name)
        self.addAsyncCleanup(hass.async_stop, force=True)
        loader.async_setup(hass)
        hass.config_entries = config_entries.ConfigEntries(hass, {})
        await loader.async_get_custom_components(hass)
        self.assertTrue(await bootstrap.async_load_base_functionality(hass))
        await hass.config.async_set_time_zone("Europe/Vienna")
        self.register_services()

    def register_services(self):
        events = [
            event("routine", "Evening routine", 1, 18),
            event("run", "Pick Sam up", 3, 15),
            event("planned", "Pack shoes", 4, 19, "WiBi reminder:\nShoes"),
        ]
        answer = {
            "summary": "Pack <shoes>",
            "actions": [
                {"type": "create_calendar_event", "title": "Pack bag",
                 "datetime": at(2, 19), "description": "Bag", "duration_minutes": 5,
                 "reason": "Evening before"},
                {"type": "append_calendar_reminder", "event_index": 0,
                 "description": "Bag", "reason": "Routine"},
            ],
            "school_free_dates": [at(3, 0)[:10]],
            "event_moves": [{"reminder_index": 0, "new_datetime": at(6, 19)}],
        }

        def generate(_data):
            if self.ai_fails:
                raise HomeAssistantError("AI is down")
            return {"data": f"```json\n{json.dumps(answer)}\n```"}

        responses = {
            "ai_task.generate_data": generate,
            "wibi.get_calendar_events": lambda _data: {"events": events},
            "wibi.download_attachments": lambda _data: {
                "attachments": [{"file": "/tmp/a.pdf", "name": "a.pdf"}]
            },
            "telegram_bot.send_message": self.press_button,
        }
        for action in (
            *responses,
            "telegram_bot.send_document",
            "telegram_bot.answer_callback_query",
            "telegram_bot.edit_replymarkup",
            "wibi.set_school_free_days",
            "wibi.remove_calendar_event",
            "wibi.move_calendar_event",
            "wibi.append_calendar_reminder",
            "calendar.create_event",
            "tts.speak",
            "test.extra",
        ):

            async def handle(call, action=action):
                self.calls.append((action, dict(call.data)))
                respond = responses.get(action)
                return respond(call.data) if respond else None

            self.hass.services.async_register(
                *action.split("."), handle, supports_response=SupportsResponse.OPTIONAL
            )

    def press_button(self, data):
        if "inline_keyboard" not in data:
            return
        buttons = data["inline_keyboard"][0].split(",")
        button = buttons[0 if self.press == "yes" else 1]
        self.hass.loop.call_later(
            0.05,
            self.hass.bus.async_fire,
            "telegram_callback",
            {"data": button.split(":")[1].strip(), "id": "7", "chat_id": 5,
             "message": {"message_id": 9}},
        )

    async def start(self, inputs):
        from custom_components.wibi.blueprints import async_install_blueprints

        await async_install_blueprints(self.hass)
        automation = {
            "id": "test",
            "alias": "Test",
            "use_blueprint": {"path": PATH, "input": inputs},
        }
        (self.config / "automations.yaml").write_text(json.dumps([automation]), "utf-8")
        config = await ha_config.async_hass_config_yaml(self.hass)
        self.assertTrue(await async_setup_component(self.hass, "automation", config))
        await self.hass.async_start()
        self.assertEqual(self.hass.states.get("automation.test").state, "on")

    async def message(self, **changes):
        self.calls.clear()
        self.hass.bus.async_fire("wibi_new_message", {**MESSAGE, **changes})
        await asyncio.sleep(1)
        return [action for action, _data in self.calls]

    def data(self, action):
        return [data for name, data in self.calls if name == action]

    async def test_required_inputs_only(self):
        await self.start(REQUIRED)
        self.assertEqual(
            await self.message(),
            ["ai_task.generate_data", "telegram_bot.send_message",
             "wibi.set_school_free_days"],
        )
        text = self.data("telegram_bot.send_message")[0]["message"]
        self.assertIn("<b>Sport &amp; &lt;Spiel&gt;</b>", text)
        self.assertIn("Pack &lt;shoes&gt;", text)
        self.assertIn(
            "No calendar is connected", self.data("ai_task.generate_data")[0]["instructions"]
        )

    async def test_confirmed_proposals_change_the_calendar(self):
        await self.start(FULL)
        actions = await self.message()
        for action in (
            "telegram_bot.send_document", "tts.speak", "test.extra",
            "wibi.remove_calendar_event", "wibi.move_calendar_event",
            "wibi.append_calendar_reminder", "calendar.create_event",
        ):
            self.assertEqual(actions.count(action), 1, action)
        created = self.data("calendar.create_event")[0]
        self.assertEqual(created["start_date_time"], at(2, 19))
        self.assertEqual(created["end_date_time"], at(2, 19).replace("19:00", "19:30"))
        self.assertIn("Deutsch", self.data("ai_task.generate_data")[0]["instructions"])

    async def test_declined_proposals_change_nothing(self):
        self.press = "no"
        await self.start(FULL)
        actions = await self.message(changed=True, previous_topic="", previous_content="")
        self.assertEqual(actions.count("telegram_bot.answer_callback_query"), 4)
        for action in (
            "wibi.remove_calendar_event", "wibi.move_calendar_event",
            "wibi.append_calendar_reminder", "calendar.create_event",
            "wibi.download_attachments",
        ):
            self.assertNotIn(action, actions)

    async def test_owned_messages_are_ignored(self):
        await self.start(FULL)
        self.assertEqual(await self.message(is_owned=True), [])

    async def test_ai_failure_still_forwards_the_message(self):
        self.ai_fails = True
        await self.start(FULL)
        actions = await self.message(is_reply=True)
        self.assertNotIn("wibi.download_attachments", actions)
        messages = self.data("telegram_bot.send_message")
        self.assertEqual(len(messages), 1)
        self.assertIn("New WiBi reply", messages[0]["message"])
        self.assertIn("Schuhe", messages[0]["message"])


if __name__ == "__main__":
    unittest.main()
