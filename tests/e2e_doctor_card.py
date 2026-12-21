"""Exercise the school notice card in Chrome with simulated Home Assistant services."""

from pathlib import Path
import unittest

from playwright.sync_api import expect, sync_playwright


COMPONENT = Path(__file__).parents[1] / "custom_components/wibi"
STUB = """
customElements.define("home-assistant", class extends HTMLElement {});
window.sent = [];
window.failTranslation = true;
window.cooldown = 0;
window.viewer = "one";
window.names = {};
const pupils = [
  {id: "a", class_id: "class-a", name: "Casey Example", first_name: "Casey"},
  {id: "b", class_id: "class-b", name: "Riley Example", first_name: "Riley"},
];
const weekdays = ["Sonntag", "Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag"];
const days = Array.from({length: 31}, (_, i) => {
  const day = new Date(Date.UTC(2030, 4, 16 + i));
  const date = day.toISOString().slice(0, 10);
  return {date, label: weekdays[day.getUTCDay()] + ", " + date.slice(8) + "." + date.slice(5, 7) + ".",
    weekend: [0, 6].includes(day.getUTCDay()),
    ...(date === "2030-05-28" ? {school_free: true, note: "Reminder: schulfrei"} : {}),
    ...(date === "2030-05-29" ? {sick: true} : {})};
});
function notice(topic, time_field) {
  const body = "{header}\\n\\n{child_name}";
  return {topic, time_field, unknown: body + " later.\\n\\n{footer}",
    timed: body + " at {" + time_field + "}.\\n\\n{footer}",
    date_unknown: body + " on {day}.\\n\\n{footer}",
    date_timed: body + " on {day} at {" + time_field + "}.\\n\\n{footer}"};
}
async function callWS({service, service_data: data}) {
  if (service === "get_doctor_visit") {
    const pupil = pupils.find(p => p.id === data.pupil_id);
    return {response: {pupils, pupil, days, parent_name: names[viewer] || "", cooldown_seconds: cooldown,
      letter: {header: "Hallo,", footer: "Vielen Dank!"},
      letter_choices: {headers: ["Hallo,", "Guten Abend,"], footers: ["Vielen Dank!", "Viele Grüße"]}, teachers: pupil ? [
        {id: "t1", name: "Teacher A"}, {id: "t2", name: "Teacher B"}
      ] : [], translation_available: true, target_language: "German",
      time_slots: Array.from({length: 20}, (_, i) =>
        String(8 + (i >> 1)).padStart(2, "0") + (i % 2 ? ":30" : ":00")),
      notices: {doctor_visit: notice("Arzttermin", "arrival_time"), late_pickup: notice("Pickup", "pickup_time"),
        early_pickup: {topic: "Early", time_field: "pickup_time", time_required: true,
          timed: "{header}\\n\\n{child_name} early at {pickup_time}.\\n\\n{footer}",
          date_timed: "{header}\\n\\n{child_name} early on {day} at {pickup_time}.\\n\\n{footer}"},
        sick_day: {topic: "Krankmeldung", time_field: null, unknown: "{header}\\n\\n{child_name} sick today.\\n\\n{footer}",
          tomorrow_unknown: "{header}\\n\\n{child_name} sick tomorrow.\\n\\n{footer}",
          date_unknown: "{header}\\n\\n{child_name} sick on {day}.\\n\\n{footer}"}}}};
  }
  if (service === "set_notice_parent_name") return {response: {name: names[viewer] = data.name}};
  if (service === "translate_doctor_visit") {
    window.translationRequest = data;
    if (failTranslation) throw Error("No translation available");
    if (data.template.startsWith("я можу")) return {response: {kind: "late_pickup", time: "16:30",
      template: "Hallo,\\n\\nich kann {child_name} heute um {pickup_time} Uhr abholen.\\n\\nVielen Dank!"}};
    if (data.template.startsWith("пізніше")) return {response: {kind: "late_pickup", time: "unknown",
      template: "Hallo,\\n\\nich hole {child_name} heute später ab.\\n\\nVielen Dank!"}};
    const day = data.template.includes("завтра") ? "2030-05-17" :
      data.template.includes("6 червня") ? "2030-06-06" : data.day;
    return {response: {kind: data.kind, time: data.time, day, template: "Guten Morgen,\\n\\nwegen eines Arzttermins kommt {child_name} am {day} um {arrival_time} Uhr.\\n\\nViele Grüße\\n{name}"}};
  }
  if (!["send_doctor_visit", "send_late_pickup", "send_early_pickup", "send_sick_day"].includes(service)) throw Error("Unexpected action");
  sent.push({service, ...data});
  cooldown = 60;
  return {response: {teacher_ids: data.teacher_ids}};
}
customElements.whenDefined("wibi-doctor-visit-card").then(() => {
  const card = document.createElement("wibi-doctor-visit-card");
  document.body.append(card);
  card.hass = {user: {id: viewer}, callWS};
});
"""


def open_card(playwright):
    browser = playwright.chromium.launch(channel="chrome")
    page = browser.new_page(viewport={"width": 360, "height": 800})

    def route(request):
        path = request.request.url.split("/")[-1].split("?")[0]
        if path in ("doctor-visit-card.js", "notice-editor.js"):
            request.fulfill(path=COMPONENT / path, content_type="application/javascript")
        else:
            request.fulfill(
                content_type="text/html",
                body='<script type="module" src="/doctor-visit-card.js"></script>',
            )

    page.route("http://wibi.test/**", route)
    page.add_init_script(STUB)
    page.clock.install()
    page.goto("http://wibi.test/")
    return browser, page


def strip_offset(page):
    return page.locator("#days").evaluate("strip => strip.scrollLeft")


class DoctorCardTests(unittest.TestCase):
    def test_day_strip_reveals_the_month_on_swipe(self):
        with sync_playwright() as playwright:
            browser, page = open_card(playwright)
            page.get_by_label("Child and class").select_option("1")
            strip = page.locator("#days")
            weeks = strip.locator(".week")
            expect(weeks).to_have_count(5)
            expect(weeks.first.locator("button")).to_have_count(6)
            # Later weeks keep the first week's layout, including the padded last week.
            expect(weeks.last.locator("button:not(.spacer)")).to_have_count(3)
            first = weeks.first.bounding_box()
            self.assertEqual(weeks.nth(1).bounding_box()["width"], first["width"])
            later = weeks.nth(2).get_by_role("button", name="Mon", exact=False)
            self.assertEqual(strip_offset(page), 0)
            expect(strip).to_have_class("more")
            self.assertFalse(later.evaluate(
                "b => b.getBoundingClientRect().left < b.closest('#days').getBoundingClientRect().right"
            ))
            box = strip.bounding_box()
            y = box["y"] + box["height"] / 2
            for _ in range(2):
                page.mouse.move(box["x"] + box["width"] - 20, y)
                page.mouse.down()
                page.mouse.move(box["x"] + 40, y, steps=8)
                page.mouse.up()
                page.wait_for_timeout(600)
            self.assertAlmostEqual(strip_offset(page), weeks.nth(2).evaluate(
                "w => w.offsetLeft - w.parentElement.firstElementChild.offsetLeft"), delta=1)
            expect(page.locator("#days [aria-pressed=true]")).to_have_text("Today16.05")
            strip.evaluate("s => s.scrollTo({left: s.scrollWidth})")
            expect(strip).not_to_have_class("more")
            strip.evaluate("s => s.scrollTo({left: 2 * (s.clientWidth + 8)})")
            expect(strip).to_have_class("more")
            later.click()
            expect(later).to_have_attribute("aria-pressed", "true")
            expect(page.locator("#body")).to_contain_text("Riley on Montag, 03.06.")
            page.mouse.move(box["x"] + 40, y)
            page.mouse.down()
            page.mouse.move(box["x"] + box["width"] - 20, y, steps=8)
            page.mouse.up()
            page.wait_for_timeout(600)
            weeks.first.get_by_role("button", name="Today", exact=False).click()
            self.assertEqual(strip_offset(page), 0)
            page.evaluate("window.failTranslation = false")
            page.get_by_text("Edit message", exact=True).click()
            page.get_by_role("textbox", name="Message wording").fill("6 червня Марта прийде пізніше")
            page.get_by_role("button", name="Translate to German").click()
            june = weeks.nth(3).get_by_role("button", name="Thu", exact=False)
            expect(june).to_have_attribute("aria-pressed", "true")
            page.wait_for_timeout(600)
            self.assertGreater(strip_offset(page), 0)
            self.assertTrue(june.evaluate(
                "b => b.getBoundingClientRect().right <= b.closest('#days').getBoundingClientRect().right + 1"
            ))
            self.assertTrue(
                page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            )
            browser.close()

    def test_school_free_day_is_marked_and_not_selectable(self):
        with sync_playwright() as playwright:
            browser, page = open_card(playwright)
            page.get_by_label("Child and class").select_option("1")
            free = page.locator("#days button.free")
            expect(free).to_have_count(1)
            expect(free).to_have_text("🏖️28.05")
            expect(free).to_be_disabled()
            expect(free).to_have_attribute("aria-label", "School-free · Dienstag, 28.05.")
            expect(free).to_have_attribute("title", "Dienstag, 28.05. · Schulfrei\nReminder: schulfrei")
            browser.close()

    def test_sick_day_is_marked_and_not_selectable(self):
        with sync_playwright() as playwright:
            browser, page = open_card(playwright)
            page.get_by_label("Child and class").select_option("1")
            sick = page.locator("#days button.sick")
            expect(sick).to_have_count(1)
            expect(sick).to_have_text("🤒29.05")
            expect(sick).to_be_disabled()
            expect(sick).to_have_attribute("aria-label", "Reported sick · Mittwoch, 29.05.")
            browser.close()

    def test_translate_reads_text_still_being_composed(self):
        # Android keyboards and voice typing keep text in an IME composition until it is committed.
        with sync_playwright() as playwright:
            browser, page = open_card(playwright)
            page.get_by_label("Child and class").select_option("0")
            page.get_by_text("Edit message", exact=True).click()
            draft = page.get_by_role("textbox", name="Message wording")
            draft.fill("{header} ")
            draft.press("Control+End")
            text = "я заберу дитину о 16:30"
            page.context.new_cdp_session(page).send(
                "Input.imeSetComposition",
                {"text": text, "selectionStart": len(text), "selectionEnd": len(text)},
            )
            page.evaluate("window.failTranslation = false")
            page.get_by_role("button", name="Translate to German").click()
            expect(page.get_by_role("status")).to_contain_text("Translation ready")
            self.assertEqual(
                page.evaluate("translationRequest.template"), "{header} " + text
            )
            browser.close()

    def test_review_and_send(self):
        with sync_playwright() as playwright:
            browser, page = open_card(playwright)
            send = page.get_by_role("button", name="Send", exact=True)
            preview = page.locator("#body")
            pupil = page.get_by_label("Child and class")
            time = page.get_by_label("Arrival at school")
            expect(send).to_be_disabled()
            pupil.select_option("1")
            expect(send).to_be_enabled()
            expect(preview).to_contain_text("Riley later.")
            edit = page.get_by_text("Edit message", exact=True)
            edit.click()
            draft = page.get_by_role("textbox", name="Message wording")
            translate = page.get_by_role("button", name="Translate to German")
            kind = page.get_by_role("combobox", name="Template", exact=True)
            source = "я можу забрати сьогодні о 16:30"
            draft.fill(source)
            expect(send).to_be_disabled()
            translate.click()
            expect(page.get_by_role("status")).to_contain_text(
                "No translation available"
            )
            expect(kind).to_have_value("doctor_visit")
            expect(time).to_have_value("")
            expect(draft).to_have_text(source)
            page.evaluate("window.failTranslation = false")
            translate.click()
            expect(kind).to_have_value("late_pickup")
            expect(page.get_by_label("Pickup time")).to_have_value("16:30")
            expect(preview).to_contain_text(
                "ich kann Riley heute um 16:30 Uhr abholen."
            )
            expect(draft).to_contain_text(
                "ich kann {child_name} heute um {pickup_time} Uhr abholen."
            )
            expect(send).to_be_enabled()
            self.assertEqual(page.evaluate("sent.length"), 0)
            self.assertEqual(
                page.evaluate("translationRequest"),
                {
                    "template": source,
                    "kind": "doctor_visit",
                    "time": "unknown",
                    "day": "2030-05-16",
                },
            )
            kind.select_option("doctor_visit")
            expect(draft).to_contain_text("{child_name} later.")
            draft.fill("   ")
            expect(translate).to_be_disabled()
            kind.select_option("late_pickup")
            expect(draft).to_contain_text(
                "ich kann {child_name} heute um {pickup_time} Uhr abholen."
            )
            draft.fill("")
            kind.select_option("doctor_visit")
            expect(draft).to_contain_text("{child_name} later.")
            draft.fill("")
            page.reload()
            pupil.select_option("1")
            expect(preview).to_contain_text("Riley later.")
            first_week = page.locator("#days .week").first
            expect(
                first_week.get_by_role("button", name="Weekend", exact=False)
            ).to_be_disabled()
            expect(first_week.locator("button")).to_have_count(6)
            first_week.get_by_role("button", name="Fri", exact=False).click()
            expect(preview).to_contain_text("Riley on Freitag, 17.05.")
            time.select_option("10:30")
            page.get_by_text("Edit message", exact=True).click()
            badge = page.locator("#badges").get_by_role(
                "button", name="{name}", exact=True
            )
            expect(badge).to_be_disabled()
            page.evaluate("""() => {
              window.entitySearches = 0;
              window.addEventListener("keydown", event => {
                if (event.key.toLowerCase() === "e") {
                  event.preventDefault();
                  window.entitySearches++;
                }
              });
            }""")
            draft.fill("")
            draft.press("e")
            expect(draft).to_have_text("e")
            parent_name = page.get_by_label("Parent name")
            parent_name.press("e")
            expect(parent_name).to_have_value("e")
            self.assertEqual(page.evaluate("entitySearches"), 0)
            parent_name.fill("")
            page.get_by_text("Edit message", exact=True).press("e")
            self.assertEqual(page.evaluate("entitySearches"), 1)
            draft.fill("Dear school, {child_name} on {day} at {arrival_time}. From !")
            draft.press("End")
            draft.press("ArrowLeft")
            badge.click()
            expect(draft).to_have_text(
                "Dear school, {child_name} on {day} at {arrival_time}. From {name}!"
            )
            expect(badge).to_be_disabled()
            draft.evaluate("""el => {
              const clipboardData = new DataTransfer();
              clipboardData.setData("text/plain", "{name}");
              el.dispatchEvent(new ClipboardEvent("paste", {clipboardData, bubbles: true}));
            }""")
            expect(draft.locator(".chip", has_text="{name}")).to_have_count(1)
            draft.press("Backspace")
            expect(badge).to_be_enabled()
            badge.click()
            draft.get_by_role("button", name="Remove {name}").click()
            expect(badge).to_be_enabled()
            badge.click()
            page.get_by_label("Parent name").fill("Morgan")
            page.get_by_role("button", name="Save name").click()
            expect(preview).to_contain_text("From Morgan!")
            time.select_option("unknown")
            expect(preview).to_contain_text("Riley on Freitag, 17.05.")
            time.select_option("10:30")
            expect(preview).to_contain_text("From Morgan!")
            page.reload()
            pupil.select_option("1")
            expect(time).to_have_value("10:30")
            expect(preview).to_contain_text(
                "Dear school, Riley on Freitag, 17.05. at 10:30."
            )
            page.get_by_text("Edit message", exact=True).click()
            page.get_by_label("Parent name").fill("Morgan")
            page.get_by_role("button", name="Save name").click()
            page.get_by_label("Teacher A").uncheck()
            page.get_by_role("button", name="Today", exact=False).click()
            time.select_option("09:30")
            tomorrow = "завтра Марта прийде пізніше після прийому в лікаря"
            draft.fill(tomorrow)
            translate.click()
            expect(page.get_by_role("status")).to_contain_text(
                "No translation available"
            )
            page.evaluate("window.failTranslation = false")
            translate.click()
            expect(preview).to_contain_text(
                "wegen eines Arzttermins kommt Riley am Freitag, 17.05. um 09:30 Uhr."
            )
            self.assertEqual(page.evaluate("translationRequest.day"), "2030-05-16")
            expect(
                first_week.get_by_role("button", name="Fri", exact=False)
            ).to_have_attribute("aria-pressed", "true")
            expect(draft).to_contain_text(
                "wegen eines Arzttermins kommt {child_name} am {day} um {arrival_time} Uhr."
            )
            expect(
                page.locator("#badges").get_by_role("button", name="{day}", exact=True)
            ).to_be_visible()
            draft.fill(draft.text_content().replace("Arzttermins", "Arztbesuchs"))
            time.select_option("unknown")
            expect(send).to_be_disabled()
            expect(page.locator("#sendHint")).to_contain_text("Remove {arrival_time}")
            time.select_option("09:30")
            expect(preview).to_contain_text(
                "wegen eines Arztbesuchs kommt Riley am Freitag, 17.05. um 09:30 Uhr."
            )
            page.once("dialog", lambda dialog: dialog.dismiss())
            send.click()
            self.assertEqual(page.evaluate("sent.length"), 0)
            page.once("dialog", lambda dialog: dialog.accept())
            send.click()
            expect(page.get_by_role("status")).to_contain_text("Sent to 1")
            result = page.evaluate("sent[0]")
            self.assertEqual(result["teacher_ids"], ["t2"])
            self.assertEqual(result["expected_message"], preview.text_content())
            self.assertEqual(result["day"], "2030-05-17")
            self.assertEqual(result["arrival_time"], "09:30")
            self.assertIn("am {day}", result["template"])
            self.assertIn("Arztbesuchs", result["template"])
            self.assertEqual(result["service"], "send_doctor_visit")
            page.get_by_role("button", name="New message").click()
            pupil.select_option("0")
            page.get_by_label("Template").select_option("late_pickup")
            expect(send).to_be_disabled()
            expect(preview).to_contain_text("Casey later.")
            page.clock.fast_forward(61_000)
            expect(send).to_be_enabled()
            page.once("dialog", lambda dialog: dialog.accept())
            send.click()
            expect(page.get_by_role("status")).to_contain_text("Sent to 2")
            second = page.evaluate("sent[1]")
            self.assertEqual(second["service"], "send_late_pickup")
            self.assertEqual(second["pickup_time"], "unknown")
            self.assertEqual(second["expected_message"], preview.text_content())
            self.assertTrue(
                page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            )
            browser.close()

    def test_early_pickup_needs_a_time(self):
        with sync_playwright() as playwright:
            browser, page = open_card(playwright)
            preview = page.locator("#body")
            send = page.get_by_role("button", name="Send", exact=True)
            hint = page.locator("#sendHint")
            kind = page.get_by_role("combobox", name="Template", exact=True)
            time = page.get_by_label("Pickup time")
            unknown = page.locator("#arrival option[value=unknown]")
            page.get_by_label("Child and class").select_option("1")
            kind.select_option("late_pickup")
            time.select_option("unknown")
            expect(send).to_be_enabled()
            kind.select_option("early_pickup")
            expect(unknown).to_have_count(0)
            expect(time).to_have_value("")
            expect(send).to_be_disabled()
            expect(hint).to_have_text("Select a time before sending.")
            time.select_option("13:30")
            expect(preview).to_contain_text("Riley early at 13:30.")
            expect(send).to_be_enabled()
            page.get_by_role("button", name="Fri", exact=False).first.click()
            expect(preview).to_contain_text("Riley early on Freitag, 17.05. at 13:30.")
            page.reload()
            page.get_by_label("Child and class").select_option("1")
            expect(kind).to_have_value("early_pickup")
            expect(time).to_have_value("13:30")
            expect(unknown).to_have_count(0)
            # A translation to a late pickup brings "Time unknown" back.
            page.evaluate("window.failTranslation = false")
            page.get_by_text("Edit message", exact=True).click()
            page.get_by_role("textbox", name="Message wording").fill("пізніше заберу")
            page.get_by_role("button", name="Translate to German").click()
            expect(kind).to_have_value("late_pickup")
            expect(time).to_have_value("unknown")
            expect(page.locator("#arrival option").nth(1)).to_have_text("Time unknown")
            kind.select_option("early_pickup")
            time.select_option("12:00")
            page.once("dialog", lambda dialog: dialog.accept())
            send.click()
            expect(page.get_by_role("status")).to_contain_text("Sent to 2")
            result = page.evaluate("sent[0]")
            self.assertEqual(result["service"], "send_early_pickup")
            self.assertEqual(result["pickup_time"], "12:00")
            self.assertEqual(result["expected_message"], preview.text_content())
            browser.close()

    def test_sick_notice_says_today_or_tomorrow(self):
        with sync_playwright() as playwright:
            browser, page = open_card(playwright)
            preview = page.locator("#body")
            page.get_by_label("Child and class").select_option("1")
            page.get_by_label("Template").select_option("sick_day")
            expect(page.locator("#topic")).to_have_text("Krankmeldung")
            expect(page.get_by_label("Arrival at school")).to_be_hidden()
            expect(preview).to_contain_text("Riley sick today.")
            page.get_by_role("button", name="Fri", exact=False).first.click()
            expect(preview).to_contain_text("Riley sick tomorrow.")
            page.get_by_role("button", name="Mon", exact=False).first.click()
            expect(preview).to_contain_text("Riley sick on Montag, 20.05..")
            page.get_by_role("button", name="Fri", exact=False).first.click()
            page.once("dialog", lambda dialog: dialog.accept())
            page.get_by_role("button", name="Send", exact=True).click()
            expect(page.get_by_role("status")).to_contain_text("Sent to 2")
            result = page.evaluate("sent[0]")
            self.assertEqual(result["service"], "send_sick_day")
            self.assertEqual(result["day"], "2030-05-17")
            self.assertIn("sick tomorrow", result["template"])
            self.assertNotIn("null", result)
            self.assertNotIn("arrival_time", result)
            browser.close()

    def test_reset_restores_template_and_rerolls_letter(self):
        with sync_playwright() as playwright:
            browser, page = open_card(playwright)
            preview = page.locator("#body")
            page.get_by_label("Child and class").select_option("1")
            page.get_by_label("Template").select_option("sick_day")
            page.get_by_text("Edit message", exact=True).click()
            draft = page.get_by_role("textbox", name="Message wording")
            draft.fill("{child_name} bleibt zu Hause.")
            expect(preview).to_have_text("Riley bleibt zu Hause.")
            page.get_by_role("button", name="Reset wording").click()
            expect(preview).to_have_text("Guten Abend,\n\nRiley sick today.\n\nViele Grüße")
            page.get_by_role("button", name="Fri", exact=False).first.click()
            expect(preview).to_contain_text("Riley sick tomorrow.")
            # The greeting and closing stay picked until the next reset.
            expect(preview).to_contain_text("Guten Abend,")
            browser.close()

    def test_deleting_a_selection_removes_edge_placeholders(self):
        with sync_playwright() as playwright:
            browser, page = open_card(playwright)
            page.get_by_label("Child and class").select_option("1")
            page.get_by_text("Edit message", exact=True).click()
            draft = page.get_by_role("textbox", name="Message wording")
            draft.click()
            # Select the editable text only, stopping short of {header} and {footer}.
            draft.evaluate("""input => {
              const texts = [...input.childNodes].filter(n => n.nodeType === Node.TEXT_NODE && n.length);
              const range = document.createRange();
              range.setStart(texts[0], 0);
              range.setEnd(texts.at(-1), texts.at(-1).length);
              const selection = input.getRootNode().getSelection?.() ?? getSelection();
              selection.removeAllRanges();
              selection.addRange(range);
            }""")
            page.keyboard.press("Backspace")
            expect(draft).to_have_text("")
            expect(draft.locator(".chip")).to_have_count(0)
            page.keyboard.type("Hi {child_name}")
            expect(page.locator("#body")).to_have_text("Hi Riley")
            browser.close()

    def test_selection_covers_whole_placeholders(self):
        with sync_playwright() as playwright:
            browser, page = open_card(playwright)
            page.get_by_label("Child and class").select_option("1")
            page.get_by_text("Edit message", exact=True).click()
            draft = page.get_by_role("textbox", name="Message wording")
            draft.fill("Heute {child_name} kommt {day} nicht.")
            chip = draft.locator(".chip").first.bounding_box()
            y = chip["y"] + chip["height"] / 2
            # A drag that ends halfway into a placeholder takes all of it.
            page.mouse.move(chip["x"] - 25, y)
            page.mouse.down()
            page.mouse.move(chip["x"] + 30, y, steps=15)
            page.mouse.up()
            page.keyboard.press("Delete")
            expect(draft).to_have_text("He kommt {day} nicht.")
            # A click on a placeholder selects it, ready to be typed over.
            day = draft.locator(".chip", has_text="{day}").bounding_box()
            page.mouse.click(day["x"] + 15, day["y"] + day["height"] / 2)
            page.keyboard.type("morgen")
            expect(draft).to_have_text("He kommt morgen nicht.")
            browser.close()

    def test_keyboard_removes_adjacent_placeholders(self):
        with sync_playwright() as playwright:
            browser, page = open_card(playwright)
            page.get_by_label("Child and class").select_option("1")
            page.get_by_text("Edit message", exact=True).click()
            draft = page.get_by_role("textbox", name="Message wording")
            draft.fill("Heute{child_name}kommt{day}.")
            draft.click()
            place = """(input, [index, after]) => {
              const chip = input.querySelectorAll(".chip")[index];
              const range = document.createRange();
              if (after) range.setStartAfter(chip); else range.setStartBefore(chip);
              range.collapse(true);
              const selection = input.getRootNode().getSelection?.() ?? getSelection();
              selection.removeAllRanges();
              selection.addRange(range);
            }"""
            draft.evaluate(place, [0, True])
            page.keyboard.press("Backspace")
            expect(draft).to_have_text("Heutekommt{day}.")
            draft.evaluate(place, [0, False])
            page.keyboard.press("Delete")
            expect(draft).to_have_text("Heutekommt.")
            page.keyboard.type("!")
            expect(draft).to_have_text("Heutekommt!.")
            # Mobile keyboards only send the input event; the editor must do the removal itself.
            draft.fill("Heute {child_name}")
            draft.evaluate(place, [0, True])
            draft.evaluate("""input => input.dispatchEvent(new InputEvent("beforeinput",
              {inputType: "deleteContentBackward", bubbles: true, cancelable: true}))""")
            expect(draft).to_have_text("Heute ")
            browser.close()


if __name__ == "__main__":
    unittest.main()
