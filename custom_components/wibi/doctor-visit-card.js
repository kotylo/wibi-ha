/** Home Assistant dashboard composer for the WiBi parent account. */
const editorUrl = new URL("./notice-editor.js", import.meta.url);
editorUrl.search = new URL(import.meta.url).search;
const { NoticeEditor } = await import(editorUrl);
// Wait for HA's scoped-element registry before defining the card.
await customElements.whenDefined("home-assistant");

// Notices can be sent for weekdays with school, not weekends, remembered school-free days
// or days the child is already reported sick.
const openDay = day => !day.weekend && !day.school_free && !day.sick;

class WibiDoctorVisitCard extends HTMLElement {
  static getStubConfig() { return {}; }
  getCardSize() { return 7; }
  setConfig() {}

  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this.shadowRoot.innerHTML = `
      <style>
        ha-card { padding: 20px; color: var(--primary-text-color) }
        header { display: flex; gap: 10px; align-items: center }
        header ha-icon { color: var(--primary-color) }
        h2 { font-size: 1.35rem; font-weight: 500; margin: 0 }
        fieldset { border: 0; padding: 0; margin: 0; min-width: 0 }
        .fields { display: grid; grid-template-columns: repeat(auto-fit, minmax(135px, 1fr)); gap: 12px }
        .fields label, details, .recipients, .preview { margin-top: 16px }
        label, legend, summary { font-weight: 500 }
        select, #draft, #parentName { display: block; box-sizing: border-box; width: 100%;
          font: inherit; color: inherit; background: var(--card-background-color);
          border: 1px solid var(--divider-color); border-radius: 6px; padding: 8px; margin-top: 6px }
        #draft { min-height: 7em; white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.8 }
        #draft::after { content: "\\200b" }
        .editor { position: relative }
        .editor #draft { padding-right: 40px }
        #reset { position: absolute; top: 4px; right: 4px; padding: 2px 8px; border: none; font-size: 1.2em; line-height: 1.4 }
        .chip, #badges button { display: inline-flex; align-items: center; border-radius: 12px;
          padding: 0 7px; background: var(--secondary-background-color); color: var(--primary-text-color); font-size: .9em }
        .chip button { padding: 0 1px 0 5px; border: none; line-height: inherit }
        .chip button::before { content: "×" }
        #badges, #days, .signature { display: flex; gap: 5px; margin-top: 8px; flex-wrap: wrap }
        #badges button { padding: 3px 8px }
        /* One week fills the card; later weeks of the month sit to the right and snap into view on swipe. */
        #days { flex-wrap: nowrap; margin-top: 14px; gap: 8px; overflow-x: auto; scroll-snap-type: x mandatory;
          scrollbar-width: none; overscroll-behavior-x: contain }
        #days::-webkit-scrollbar { display: none }
        /* A short fade on the right edge hints that later weeks are a swipe away. */
        #days.more { -webkit-mask-image: linear-gradient(to left, transparent, #000 18px);
          mask-image: linear-gradient(to left, transparent, #000 18px) }
        #days.dragging { scroll-snap-type: none; cursor: grabbing; user-select: none }
        #days .week { display: flex; gap: 5px; flex: 0 0 100%; scroll-snap-align: start }
        #days .spacer { visibility: hidden }
        #days button { flex: 1; min-width: 0; padding: 6px 0; font-size: .85em }
        #days small { margin-top: 3px; font-size: .9em }
        #days [aria-pressed=true] { border-color: var(--primary-color); background: var(--secondary-background-color); font-weight: 600 }
        #days .weekend { flex-grow: 1.3 }
        .signature { align-items: end; margin-top: 14px }
        .signature label { flex: 1 }
        summary, button { cursor: pointer }
        small { display: block; margin-top: 8px; color: var(--secondary-text-color) }
        .preview { padding: 14px; background: var(--secondary-background-color); border-radius: 8px }
        #body { white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.5; margin: 8px 0 0 }
        #teachers { display: flex; flex-wrap: wrap; gap: 4px 16px }
        #teachers label { display: flex; align-items: center; min-height: 36px; gap: 6px; font-weight: normal }
        input[type=checkbox] { accent-color: var(--primary-color); width: 18px; height: 18px }
        .actions { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 16px }
        button { font: inherit; color: var(--primary-color); border: 1px solid var(--divider-color);
          border-radius: 6px; background: transparent; padding: 8px 14px }
        #send { background: var(--primary-color); color: var(--text-primary-color); border-color: transparent }
        button:disabled { opacity: .5; cursor: default }
        #status:not(:empty) { margin-top: 12px }
      </style>
      <ha-card><header><ha-icon icon="mdi:email-outline"></ha-icon><h2>School notice</h2></header>
        <fieldset id="form"><div class="fields">
          <label>Template<select id="kind">
            <option value="doctor_visit">Arzttermin</option>
            <option value="late_pickup">Late pickup</option>
            <option value="early_pickup">Early pickup</option>
            <option value="sick_day">Krankmeldung</option>
          </select></label>
          <label>Child and class<select id="pupil"></select></label>
          <label id="timeField"><span id="timeLabel">Arrival at school</span><select id="arrival"></select></label>
        </div>
        <div id="days" role="group" aria-label="School day"></div>
        <fieldset class="recipients"><legend>Send to</legend><div id="teachers"></div></fieldset>
        <details><summary>Edit message</summary>
          <div class="editor">
            <div id="draft" contenteditable="true" role="textbox" aria-multiline="true" aria-label="Message wording"></div>
            <button id="reset" type="button" title="Reset to the template wording with a new greeting and closing"
              aria-label="Reset wording">↻</button>
          </div>
          <div id="badges" role="group" aria-label="Insert placeholder"></div>
          <div class="signature"><label>Parent name<input id="parentName" maxlength="100" autocomplete="off"></label>
          <button id="saveName">Save name</button></div>
        </details>
        <section class="preview" aria-label="Message preview">
          <strong id="topic">Arzttermin</strong><p id="body"></p>
        </section>
        <div class="actions"><button id="translate">Translate</button>
          <button id="send">Send</button></div>
        <small id="sendHint" aria-live="polite"></small>
        </fieldset>
        <div id="status" role="status"></div>
        <button id="reload" hidden>Reload roster</button>
        <button id="again" hidden>New message</button>
      </ha-card>`;
    this.el = Object.fromEntries([...this.shadowRoot.querySelectorAll("[id]")].map(e => [e.id, e]));
    this.pupils = [];
    this.memory = new Map();
    this.cooldownUntil = 0;
    this.el.pupil.onchange = () => this.load(this.pupils[this.el.pupil.value]);
    this.el.kind.onchange = () => {
      this.el.arrival.value = "";
      this.showVariant();
    };
    this.el.arrival.onchange = () => this.showVariant();
    // Keep typing and native editing commands local to the focused text field.
    for (const field of [this.el.draft, this.el.parentName]) {
      field.addEventListener("keydown", event => event.stopPropagation());
    }
    this.editor = new NoticeEditor(this.el.draft, this.el.badges, () => {
      this.store(this.draftKey, this.editor.value);
      this.el.status.textContent = "";
      this.update();
    });
    this.el.parentName.oninput = () => this.update();
    this.el.saveName.onclick = () => this.run("Saving name…", async () => {
      const result = await this.call("set_notice_parent_name", {name: this.el.parentName.value.trim()});
      this.parentName = this.el.parentName.value = result.name;
      return "Parent name saved.";
    });
    this.el.teachers.onchange = () => this.update();
    this.el.translate.onclick = () => this.translate();
    this.el.reset.onclick = () => this.reset();
    this.el.send.onclick = () => this.send();
    this.el.reload.onclick = () => this.load();
    this.dragDays();
    this.el.again.onclick = () => {
      this.sent = false;
      this.el.again.hidden = true;
      this.store("translated/" + this.el.kind.value, "");
      this.day = null;
      this.el.arrival.value = "";
      this.load();
    };
  }

  set hass(hass) {
    const initial = !this._hass;
    this._hass = hass;
    if (initial) {
      this.restoreSelection = true;
      this.load();
    } else if (this.isConnected && !this.busy && !this.sent && Date.now() >= this.nextDayAt) {
      this.refreshDays();
    }
  }

  async refreshDays() {
    // Long-lived dashboards may wake after midnight with an old picker.
    this.nextDayAt = Infinity;
    try {
      const data = await this.call("get_doctor_visit", {});
      if (this.busy) {
        this.nextDayAt = 0;
        return;
      }
      this.setDays(data, this.day);
      this.drawDays();
      this.showVariant();
    } catch {
      this.nextDayAt = Date.now() + 60000;
    }
  }

  setDays(data, preferred) {
    this.days = data.days;
    this.nextDayAt = data.next_day_at * 1000;
    this.day = this.days.find(d => d.date === preferred && openDay(d))?.date ??
      this.days.find(openDay).date;
  }

  store(key, value) {
    const id = this._hass.user?.id;
    const path = "wibi/notice/" + id + "/" + key;
    if (value !== undefined) this.memory.set(path, value);
    try {
      if (id && value !== undefined) localStorage.setItem(path, value);
      if (id) return localStorage.getItem(path) ?? this.memory.get(path);
    } catch { /* Browser storage can be unavailable in private dashboards. */ }
    return this.memory.get(path);
  }

  setCooldown(seconds) {
    this.cooldownUntil = Date.now() + seconds * 1000;
    clearTimeout(this.cooldownTimer);
    if (seconds > 0) this.cooldownTimer = setTimeout(() => this.update(), seconds * 1000 + 20);
  }

  async call(service, service_data) {
    const result = await this._hass.callWS({
      type: "call_service", domain: "wibi", service, service_data, return_response: true,
    });
    return result.response;
  }

  async run(label, action) {
    if (this.busy) return;
    this.busy = true;
    this.el.reload.hidden = true;
    this.el.status.textContent = label;
    this.update();
    try {
      this.el.status.textContent = await action();
    } catch (err) {
      this.el.status.textContent = err.message || String(err);
      this.el.reload.hidden = false;
    } finally {
      this.busy = false;
      this.update();
    }
  }

  async load(pupil) {
    this.selected = null;
    this.el.teachers.replaceChildren();
    await this.run("Loading class roster…", async () => {
      const data = await this.call("get_doctor_visit",
        pupil ? { pupil_id: pupil.id, class_id: pupil.class_id } : {});
      this.pupils = data.pupils;
      this.selected = data.pupil;
      this.canTranslate = data.translation_available;
      this.el.translate.textContent = "Translate to " + data.target_language;
      this.el.translate.title = this.canTranslate ? "" : "Select a translation script in WiBi settings.";
      this.notices = data.notices;
      this.letter = data.letter;
      this.letterChoices = data.letter_choices;
      this.parentName = this.el.parentName.value = data.parent_name;
      this.setCooldown(data.cooldown_seconds);
      const restore = this.restoreSelection;
      this.restoreSelection = false;
      if (restore && this.notices[this.store("kind")]) this.el.kind.value = this.store("kind");
      const time = (restore ? this.store("time") : this.el.arrival.value) || "";
      const day = restore ? this.store("day") : this.day;
      this.setDays(data, day);
      const chooseTime = new Option("Select a time", "");
      chooseTime.disabled = true;
      this.unknownTime = new Option("Time unknown", "unknown");
      this.el.arrival.replaceChildren(chooseTime, this.unknownTime,
        ...data.time_slots.map(slot => new Option(slot, slot)));
      this.el.arrival.value = data.time_slots.includes(time) || time === "unknown" ? time : "";
      this.drawDays();
      this.showVariant();
      const choices = this.pupils.map((child, index) =>
        new Option([child.name, child.class_name].filter(Boolean).join(" · "), String(index)));
      const placeholder = new Option("Select a child", "");
      placeholder.disabled = true;
      this.el.pupil.replaceChildren(placeholder, ...choices);
      const index = this.pupils.findIndex(p => p.id === data.pupil?.id && p.class_id === data.pupil?.class_id);
      this.el.pupil.value = index < 0 ? "" : String(index);
      for (const teacher of data.teachers) {
        const label = document.createElement("label");
        const box = document.createElement("input");
        box.type = "checkbox";
        box.checked = true;
        box.value = teacher.id;
        label.append(box, document.createTextNode(teacher.name));
        this.el.teachers.append(label);
      }
      if (!this.pupils.length) return "No active pupils in this WiBi account.";
      if (this.selected && !data.teachers.length) return "No active teachers in this class.";
      return "";
    });
  }

  get teacherIds() {
    return [...this.el.teachers.querySelectorAll("input:checked")].map(box => box.value);
  }

  /** Lets mouse users drag the day strip the way touch users swipe it. */
  dragDays() {
    const strip = this.el.days;
    strip.addEventListener("scroll", () => this.fadeDays(), { passive: true });
    strip.addEventListener("pointerdown", down => {
      if (down.pointerType !== "mouse" || down.button !== 0) return;
      const left = strip.scrollLeft;
      let dragged = false;
      const move = event => {
        const distance = event.clientX - down.clientX;
        if (!dragged && Math.abs(distance) < 6) return;
        dragged = true;
        strip.classList.add("dragging");
        strip.scrollLeft = left - distance;
      };
      const up = event => {
        removeEventListener("pointermove", move);
        removeEventListener("pointerup", up);
        if (!dragged) return;
        // Settle on the next or previous week once the drag passes a fifth of the card.
        const stride = strip.clientWidth + 8;
        const shift = (down.clientX - event.clientX) / strip.clientWidth;
        const week = Math.round(left / stride) + (Math.abs(shift) > 0.2 ? Math.sign(shift) : 0);
        strip.classList.remove("dragging");
        strip.scrollTo({ left: week * stride, behavior: "smooth" });
        // The release must not also pick the day under the pointer.
        const swallow = click => click.stopPropagation();
        strip.addEventListener("click", swallow, { capture: true, once: true });
        setTimeout(() => strip.removeEventListener("click", swallow, { capture: true }), 0);
      };
      addEventListener("pointermove", move);
      addEventListener("pointerup", up);
    });
  }

  fadeDays() {
    const strip = this.el.days;
    strip.classList.toggle("more", strip.scrollWidth - strip.clientWidth - strip.scrollLeft > 1);
  }

  drawDays() {
    const strip = this.el.days;
    const scroll = strip.scrollLeft;
    const days = [...this.days];
    // Pad the last week with invisible days so every week keeps the first week's widths.
    while (days.length % 7) {
      const next = new Date(days.at(-1).date + "T12:00:00Z");
      next.setUTCDate(next.getUTCDate() + 1);
      days.push({ date: next.toISOString().slice(0, 10), weekend: [0, 6].includes(next.getUTCDay()), spacer: true });
    }
    const weeks = [];
    let selected;
    for (let i = 0; i < days.length; i++) {
      if (i % 7 === 0) weeks.push(document.createElement("div"));
      const week = weeks.at(-1);
      week.className = "week";
      const last = i - (i % 7) + 6;
      const day = days[i];
      const button = document.createElement("button");
      week.append(button);
      if (day.spacer) {
        button.className = "spacer" + (day.weekend ? " weekend" : "");
        button.disabled = true;
        button.setAttribute("aria-hidden", "true");
        if (day.weekend && days[i + 1]?.weekend && i < last) i++;
        continue;
      }
      const date = document.createElement("small");
      date.textContent = day.label.split(", ")[1].slice(0, -1);
      button.title = day.label;
      if (day.weekend) {
        button.disabled = true;
        button.className = "weekend";
        button.textContent = "🌴";
        if (days[i + 1]?.weekend && !days[i + 1].spacer && i < last) {
          const end = days[++i];
          button.title += " – " + end.label;
          const start = day.date.slice(0, 7) === end.date.slice(0, 7) ? day.date.slice(-2) : date.textContent;
          date.textContent = start + "–" + end.label.split(", ")[1].slice(0, -1);
        }
        button.setAttribute("aria-label", "Weekend · " + button.title);
      } else if (day.school_free) {
        // Remembered from a school notice; no notice can be sent for this day.
        button.disabled = true;
        button.className = "free";
        button.textContent = "🏖️";
        button.title += " · Schulfrei" + (day.note ? "\n" + day.note : "");
        button.setAttribute("aria-label", "School-free · " + day.label);
      } else if (day.sick) {
        // A Krankmeldung was sent for this child; no further notice is sent that day.
        button.disabled = true;
        button.className = "sick";
        button.textContent = "🤒";
        button.title += " · Krankgemeldet";
        button.setAttribute("aria-label", "Reported sick · " + day.label);
      } else {
        button.textContent = i === 0 ? "Today" : new Intl.DateTimeFormat(this._hass.locale?.language || "en",
          { weekday: "short", timeZone: "UTC" }).format(new Date(day.date + "T12:00:00Z"));
        button.setAttribute("aria-pressed", String(this.day === day.date));
        if (this.day === day.date) selected = week;
        button.onclick = () => {
          this.day = day.date;
          this.drawDays();
          this.showVariant();
        };
      }
      button.append(date);
    }
    strip.replaceChildren(...weeks);
    strip.scrollLeft = scroll;
    // Bring a day chosen elsewhere, such as by translation or a restored draft, into view.
    const target = selected ? selected.offsetLeft - weeks[0].offsetLeft : 0;
    if (selected && Math.abs(strip.scrollLeft - target) > 1) strip.scrollTo({ left: target, behavior: "smooth" });
    this.fadeDays();
  }

  /** Offer "Time unknown" only for notices that can be sent without a time. */
  offerTimes(notice) {
    const select = this.el.arrival;
    if (!notice.time_required) {
      if (!this.unknownTime.isConnected) select.options[0].after(this.unknownTime);
      return;
    }
    if (select.value === "unknown") select.value = "";
    this.unknownTime.remove();
  }

  showVariant(translated) {
    const kind = this.el.kind.value;
    const notice = this.notices[kind];
    this.offerTimes(notice);
    const dated = this.day !== this.days[0].date;
    // Untimed notices such as Krankmeldung have their own wording for tomorrow.
    const tomorrow = this.day === this.days[1]?.date && notice.tomorrow_unknown !== undefined;
    // A notice that requires a time only has timed wordings, also before the time is chosen.
    const timed = Boolean(notice.time_required ||
      (notice.time_field && this.el.arrival.value && this.el.arrival.value !== "unknown"));
    const timing = (tomorrow ? "tomorrow_" : dated ? "date_" : "") + (timed ? "timed" : "unknown");
    const translatedKey = "translated/" + kind;
    if (translated !== undefined) this.store(translatedKey, translated);
    this.draftKey = this.store(translatedKey)?.trim() ? translatedKey : "draft/" + kind + "/" + timing;
    this.store("kind", kind);
    this.store("time", this.el.arrival.value);
    this.store("day", this.day);
    const saved = this.store(this.draftKey);
    const draft = saved?.trim() ? saved : notice[timing];
    if (draft !== this.editor.value) this.editor.render(draft);
    this.required = ["child_name", ...(dated && !tomorrow ? ["day"] : []), ...(timed ? [notice.time_field] : [])];
    this.editor.setFields([...new Set([...this.required, "day", "name", "header", "footer"])]);
    this.el.topic.textContent = notice.topic;
    this.el.timeLabel.textContent = notice.time_field === "pickup_time" ? "Pickup time" : "Arrival at school";
    this.el.timeField.hidden = !notice.time_field;
    this.el.status.textContent = "";
    this.update();
  }

  /** Drop edited and translated wording for this notice and pick a new greeting and closing. */
  reset() {
    const kind = this.el.kind.value;
    this.store("translated/" + kind, "");
    for (const timing of ["unknown", "timed", "date_unknown", "date_timed", "tomorrow_unknown"]) {
      this.store("draft/" + kind + "/" + timing, "");
    }
    const other = (list, current) => {
      const fresh = (list ?? []).filter(text => text !== current);
      return fresh.length ? fresh[Math.floor(Math.random() * fresh.length)] : current;
    };
    if (this.letter) {
      this.letter = {
        header: other(this.letterChoices?.headers, this.letter.header),
        footer: other(this.letterChoices?.footers, this.letter.footer),
      };
    }
    this.showVariant();
  }

  update() {
    const draft = this.editor.value;
    const notice = this.notices?.[this.el.kind.value];
    const required = this.required ?? [];
    const allowed = new Set([...required, "day", "header", "footer", "name"]);
    const found = [...draft.matchAll(/\{(\w+)\}/g)].map(m => m[1]);
    const unexpected = found.filter(key => !allowed.has(key));
    const valid = required.every(key => found.includes(key)) && !unexpected.length &&
      new Set(found).size === found.length && !/[{}]/.test(draft.replace(/\{\w+\}/g, ""));
    // Freeze the actual greeting and closing in the reviewed template sent to HA.
    let footer = this.letter?.footer ?? "";
    if (draft.includes("{name}") || !this.parentName) footer = footer.replace("{name}", "").trimEnd();
    this.reviewed = draft.replace("{header}", () => this.letter?.header ?? "").replace("{footer}", () => footer);
    const fields = {child_name: this.selected?.first_name, name: this.parentName,
      day: this.days?.find(d => d.date === this.day)?.label};
    if (notice?.time_field) fields[notice.time_field] = this.el.arrival.value;
    this.el.body.textContent = this.reviewed.replace(/\{(\w+)\}/g, (token, key) => fields[key] || token);
    this.el.form.disabled = Boolean(this.busy || this.sent || !notice);
    // Rewriting the attribute on every keystroke could interrupt an IME composition.
    const editable = String(!this.el.form.disabled);
    if (this.el.draft.contentEditable !== editable) this.el.draft.contentEditable = editable;
    this.editor.refresh();
    const unsaved = this.el.parentName.value.trim() !== (this.parentName ?? "");
    this.el.saveName.disabled = !unsaved;
    this.el.translate.disabled = !this.editor.value.trim() || !this.canTranslate || unsaved;
    const needsTime = Boolean(notice?.time_required && !this.el.arrival.value);
    const cooling = Date.now() < this.cooldownUntil;
    this.el.send.disabled = !valid || needsTime || !this.selected || !this.teacherIds.length || cooling ||
      unsaved || (this.reviewed.includes("{name}") && !this.parentName);
    let hint = "";
    if (!this.sent && notice) {
      if (cooling) hint = "You can send again at " + new Date(this.cooldownUntil).toLocaleTimeString() + ".";
      else if (unsaved) hint = "Save your parent name before sending.";
      else if (this.reviewed.includes("{name}") && !this.parentName) hint = "Set your parent name under Edit message to use {name}.";
      else if (unexpected.length) hint = "Remove " + unexpected.map(key => "{" + key + "}").join(", ") + " for the selected template and time.";
      else if (!valid) hint = (this.canTranslate ? "Translate the draft or add the required placeholders" : "Add the required placeholders") +
        " (" + required.map(key => "{" + key + "}").join(", ") + ").";
      else if (needsTime) hint = "Select a time before sending.";
    }
    this.el.sendHint.textContent = hint;
    this.el.sendHint.hidden = !hint;
  }

  async translate() {
    // Read the draft before run() locks the editor, which ends any composition in progress.
    const source = this.editor.value;
    await this.run("Translating…", async () => {
      const result = await this.call("translate_doctor_visit", {
        template: source, kind: this.el.kind.value, day: this.day,
        time: (this.notices[this.el.kind.value].time_field && this.el.arrival.value) || "unknown",
      });
      const day = result.day ?? this.day;
      if (this.days.find(d => d.date === day)?.school_free) {
        throw new Error("There is no school on the suggested day. Choose another day.");
      }
      if (this.days.find(d => d.date === day)?.sick) {
        throw new Error("The child is already reported sick on the suggested day. Choose another day.");
      }
      if (!this.days.some(d => d.date === day && openDay(d))) {
        throw new Error("The suggested day is outside the current picker. Reload the roster.");
      }
      this.store(this.draftKey, "");
      this.day = day;
      this.drawDays();
      this.el.kind.value = result.kind;
      this.offerTimes(this.notices[result.kind]);
      this.el.arrival.value = result.time;
      this.showVariant(result.template);
      return "Translation ready. Review the template, day, time, and message before sending.";
    });
  }

  async send() {
    if (this.el.form.disabled || this.el.send.disabled) return;
    const names = [...this.el.teachers.querySelectorAll("input:checked")].map(box => box.parentElement.textContent);
    if (!window.confirm(`Send “${this.el.topic.textContent}” to ${names.join(", ")}?\n\n${this.el.body.textContent}`)) return;
    await this.run("Sending…", async () => {
      const kind = this.el.kind.value;
      const timeField = this.notices[kind].time_field;
      const result = await this.call("send_" + kind, {
        pupil_id: this.selected.id, class_id: this.selected.class_id,
        ...(timeField ? {[timeField]: this.el.arrival.value || "unknown"} : {}), teacher_ids: this.teacherIds,
        day: this.day, template: this.reviewed, expected_message: this.el.body.textContent,
      });
      this.sent = true;
      this.setCooldown(60);
      this.el.again.hidden = false;
      return `Sent to ${result.teacher_ids.length} teacher(s).`;
    });
  }
}

if (!customElements.get("wibi-doctor-visit-card")) {
  customElements.define("wibi-doctor-visit-card", WibiDoctorVisitCard);
}

window.customCards = window.customCards || [];
if (!window.customCards.some((card) => card.type === "wibi-doctor-visit-card")) {
  window.customCards.push({ type: "wibi-doctor-visit-card", name: "WiBi Arzttermin & late pickup",
    description: "Send an arrival, pickup or sick notice to your child’s class teachers." });
}
