"""Exercise the dashboard and registered WiBi actions against the live Cloud AI bridge."""

import asyncio
from datetime import datetime
import http.client
import json
import os
from pathlib import Path
import re
import unittest
from unittest.mock import patch

from playwright.async_api import async_playwright, expect

from test_doctor_visit import DoctorVisitFixture, actions


COMPONENT = Path(__file__).parents[1] / "custom_components/wibi"
CLOUD_AI_CONFIG = os.environ.get("WIBI_CLOUD_AI_CONFIG")
BOOTSTRAP = """
customElements.define("home-assistant", class extends HTMLElement {});
customElements.whenDefined("wibi-doctor-visit-card").then(() => {
  const card = document.createElement("wibi-doctor-visit-card");
  document.body.append(card);
  card.hass = {user: {id: "one"}, callWS: async (request) => {
    const result = await window.callWibi(request.service, request.service_data);
    if (result.error) throw new Error(result.error);
    return result;
  }};
});
"""


@unittest.skipUnless(
    CLOUD_AI_CONFIG, "Set WIBI_CLOUD_AI_CONFIG to the bridge config.json"
)
class LiveNoticeTranslationTests(DoctorVisitFixture, unittest.IsolatedAsyncioTestCase):
    script_response_path = "data"

    async def asyncSetUp(self):
        self.config = json.loads(Path(CLOUD_AI_CONFIG).read_text(encoding="utf-8-sig"))
        self.entry.data["parent_names"] = {"one": "Morgan"}
        self.registry.async_call.side_effect = self.translate_script
        playwright = await self.enterAsyncContext(async_playwright())
        browser = await playwright.chromium.launch(channel="chrome")
        self.addAsyncCleanup(browser.close)
        self.page = await browser.new_page()
        await self.page.expose_function("callWibi", self.call_wibi)
        await self.page.route("http://wibi.test/**", self.serve_card)
        await self.page.add_init_script(BOOTSTRAP)
        await self.page.goto("http://wibi.test/")
        await self.page.get_by_text("Edit message", exact=True).click()

    async def serve_card(self, route):
        path = route.request.url.rsplit("/", 1)[-1]
        if path in ("doctor-visit-card.js", "notice-editor.js"):
            await route.fulfill(
                path=COMPONENT / path, content_type="application/javascript"
            )
        else:
            await route.fulfill(
                content_type="text/html",
                body='<script type="module" src="/doctor-visit-card.js"></script>',
            )

    async def call_wibi(self, service, data):
        try:
            action = {"get_doctor_visit": "get", "translate_doctor_visit": "translate"}[
                service
            ]
            result = await self.call(action, **data)
        except (OSError, ValueError) as err:
            return {"error": str(err)}
        if action == "translate":
            self.translation = result
        return {"response": result}

    async def translate_script(self, domain, service, data, **kwargs):
        self.assertEqual((domain, service), ("script", "translate"))
        self.ai_answer = await asyncio.to_thread(self.generate, data["prompt"])
        return {"data": self.ai_answer}

    def generate(self, prompt):
        connection = http.client.HTTPConnection(self.config["host"], 8734, timeout=150)
        try:
            connection.request(
                "POST",
                "/api/v1/chat",
                json.dumps({"input": prompt, "store": False}),
                {
                    "Authorization": "Bearer " + self.config["token"],
                    "Content-Type": "application/json",
                },
            )
            response = connection.getresponse()
            if response.status != 200:
                raise ValueError(f"Cloud AI bridge returned HTTP {response.status}.")
            return json.load(response)["output"][0]["content"]
        finally:
            connection.close()

    async def request_translation(self, source):
        draft = self.page.get_by_role("textbox", name="Message wording")
        await draft.fill(source)
        button = self.page.get_by_role("button", name="Translate to German")
        await expect(button).to_be_enabled()
        await button.click()
        status = self.page.get_by_role("status")
        await expect(status).not_to_have_text("Translating…", timeout=305_000)
        self.client.async_send_parent_message.assert_not_awaited()
        return await status.inner_text()

    async def translate(self, source):
        self.assertIn(
            "Translation ready.",
            await self.request_translation(source),
            getattr(self, "ai_answer", ""),
        )
        await expect(
            self.page.get_by_role("button", name="Send", exact=True)
        ).to_be_enabled()
        self.assertTrue(
            self.translation["template"].endswith("\n{name}"), self.translation
        )
        await expect(
            self.page.get_by_role("textbox", name="Message wording")
        ).to_have_text(self.translation["template"])
        preview = self.page.locator("#body")
        await expect(preview).to_contain_text(re.compile(r"\bMorgan\s*$"))
        return preview

    async def assert_picker(self, kind, time, day_title):
        await expect(self.page.get_by_label("Template")).to_have_value(kind)
        await expect(self.page.locator("#arrival")).to_have_value(time)
        await expect(self.page.get_by_title(day_title, exact=True)).to_have_attribute(
            "aria-pressed", "true"
        )

    async def test_pickup_today_overrides_template_and_time(self):
        await self.page.get_by_title("Freitag, 17.05.", exact=True).click()
        await self.page.get_by_label("Arrival at school").select_option("10:00")
        preview = await self.translate("я можу забрати сьогодні о 16:30")
        await self.assert_picker("late_pickup", "16:30", "Donnerstag, 16.05.")
        await expect(preview).to_contain_text("Casey")
        await expect(preview).to_contain_text("16:30")
        await expect(preview).to_contain_text(
            re.compile(r"\bab(?:zu)?hol|\bhol(?:e|en)?\b", re.I)
        )
        self.assertIn("{pickup_time}", self.translation["template"])

    async def test_name_becomes_the_selected_child_placeholder(self):
        preview = await self.translate("Марта прийде пізніше")
        await self.assert_picker("doctor_visit", "unknown", "Donnerstag, 16.05.")
        await expect(preview).to_contain_text("Casey")
        await expect(preview).to_contain_text(re.compile("später", re.I))
        template = self.translation["template"]
        self.assertEqual(template.count("{child_name}"), 1)
        self.assertNotRegex(template.casefold(), r"marta|марта|arzt")

    async def test_pickup_tomorrow_updates_day_and_time(self):
        preview = await self.translate("завтра заберу о 15")
        await self.assert_picker("late_pickup", "15:00", "Freitag, 17.05.")
        await expect(preview).to_contain_text("Freitag, 17.05.")
        await expect(preview).to_contain_text("15:00")
        self.assertEqual(self.translation["day"], "2030-05-17")
        self.assertIn("{day}", self.translation["template"])

    async def test_unsupported_pickup_time_leaves_picker_unchanged(self):
        source = "сьогодні заберу о 15:15"
        status = await self.request_translation(source)
        answer, _ = json.JSONDecoder().raw_decode(
            self.ai_answer[self.ai_answer.index("{") :]
        )
        self.assertEqual(status, answer["error"].strip())
        await expect(
            self.page.get_by_role("textbox", name="Message wording")
        ).to_have_text(source)
        await self.assert_picker("doctor_visit", "", "Donnerstag, 16.05.")
        await expect(
            self.page.get_by_role("button", name="Send", exact=True)
        ).to_be_disabled()

    async def test_abbreviated_weekday_and_pickup_time(self):
        preview = await self.translate("у вт заберу в 13:30")
        await self.assert_picker("late_pickup", "13:30", "Dienstag, 21.05.")
        await expect(preview).to_contain_text("Dienstag, 21.05.")
        await expect(preview).to_contain_text("13:30")
        self.assertEqual(self.translation["template"].count("{day}"), 1)
        self.assertEqual(self.translation["template"].count("{pickup_time}"), 1)
        await self.page.get_by_title("Donnerstag, 16.05.", exact=True).click()
        await self.page.get_by_label("Pickup time").select_option("14:00")
        await expect(preview).to_contain_text("Donnerstag, 16.05.")
        await expect(preview).to_contain_text("14:00")
        draft = self.page.get_by_role("textbox", name="Message wording")
        await expect(draft.locator(".chip", has_text="{day}")).to_have_count(1)
        await expect(draft.locator(".chip", has_text="{pickup_time}")).to_have_count(1)
        await expect(
            self.page.get_by_role("button", name="Send", exact=True)
        ).to_be_enabled()

    async def test_appointment_arrival_window_is_approximate(self):
        preview = await self.translate(
            "у середу наступного тижня прийом у лікаря о 9, у школі буде близько 10-11"
        )
        await self.assert_picker("doctor_visit", "10:00", "Mittwoch, 22.05.")
        await expect(preview).to_contain_text(
            re.compile(r"(?:gegen|etwa|ungefähr|circa|ca\.)\s+(?:um\s+)?10:00", re.I)
        )
        self.assertIn("{arrival_time}", self.translation["template"])

    async def test_running_late_means_today_with_evening_greeting(self):
        self.enterContext(
            patch.object(
                actions.dt_util, "now", return_value=datetime(2030, 5, 16, 17, 50)
            )
        )
        await self.page.get_by_label("Template").select_option("late_pickup")
        await self.page.get_by_title("Mittwoch, 22.05.", exact=True).click()
        preview = await self.translate("я вже запізнююсь, буду о 17:30")
        await self.assert_picker("late_pickup", "17:30", "Donnerstag, 16.05.")
        await expect(preview).to_contain_text("Guten Abend,")


if __name__ == "__main__":
    unittest.main()
