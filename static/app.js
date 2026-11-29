/* Khata Vaani client: mic -> STT -> /api/utterance -> read-back (TTS) -> confirm by voice. */
(() => {
  "use strict";
  const $ = (s) => document.querySelector(s);
  const $$ = (s) => Array.from(document.querySelectorAll(s));

  const store = {
    get(k, d) { try { const v = localStorage.getItem(k); return v === null ? d : JSON.parse(v); } catch { return d; } },
    set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* private mode */ } },
  };
  const rid = () => (crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random().toString(16).slice(2));

  const S = {
    sid: store.get("bk_sid", null) || rid(),
    features: {}, lang: store.get("bk_lang", null), state: "idle", voices: [],
    listening: false, busy: false, speaking: false,
    rec: null, media: null, audio: null, customers: [],
    handsFree: store.get("bk_handsfree", true), speakOn: store.get("bk_speak", true), showJson: store.get("bk_json", false),
  };
  store.set("bk_sid", S.sid);

  const LANG_BCP = { hi: "hi-IN", en: "en-IN", ta: "ta-IN", mr: "mr-IN", bn: "bn-IN" };
  const LANGS = window.BK_LANGS;
  const I18N = window.BK_I18N;
  const uiLang = () => (I18N[S.lang] ? S.lang : "hi");
  const t = (k, vars) => {
    let v = (I18N[uiLang()] || {})[k] ?? I18N.hi[k] ?? k;
    if (vars) for (const [a, b] of Object.entries(vars)) v = v.replace("{" + a + "}", b);
    return v;
  };
  const typeLabel = (type) => t("type_" + (type || "unknown"));
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;

  // ---------------------------------------------------------------- utils
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  function inr(v) {
    const n = Math.abs(Number(v) || 0);
    const s = n.toLocaleString("en-IN", { maximumFractionDigits: 2 });
    return "₹" + s;
  }
  function balHTML(b) {
    if (b > 0) return `<span class="amt due">${inr(b)}</span>`;
    if (b < 0) return `<span class="amt adv">${inr(b)} ${t("advance")}</span>`;
    return `<span class="amt zero">₹0</span>`;
  }
  function when(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    const today = new Date();
    const sameDay = d.toDateString() === today.toDateString();
    return sameDay ? d.toLocaleTimeString("hi-IN", { hour: "2-digit", minute: "2-digit" })
      : d.toLocaleDateString("hi-IN", { day: "numeric", month: "short" });
  }
  let toastT;
  function toast(msg) {
    const t = $("#toast"); t.textContent = msg; t.classList.add("show");
    clearTimeout(toastT); toastT = setTimeout(() => t.classList.remove("show"), 3200);
  }
  async function api(path, opts = {}) {
    const r = await fetch(path, {
      ...opts,
      headers: opts.body && !(opts.body instanceof FormData) ? { "Content-Type": "application/json" } : undefined,
    });
    let data = null;
    try { data = await r.json(); } catch { /* non-json */ }
    if (!r.ok) { const e = new Error((data && (data.detail || data.error)) || r.statusText); e.status = r.status; e.data = data; throw e; }
    return data;
  }

  // ---------------------------------------------------------------- chat
  function addMsg(kind, text, extra = {}) {
    const el = document.createElement("div");
    el.className = `msg ${kind}${extra.typed ? " typed" : ""}${extra.lang === "ta" ? " ta" : ""}`;
    el.textContent = text;
    if (kind === "bot" && extra.reply) {
      const b = document.createElement("button");
      b.className = "replay"; b.title = t("replay"); b.textContent = "🔊";
      b.addEventListener("click", () => speak(extra.reply));
      el.appendChild(b);
    }
    $("#chat").appendChild(el);
    while ($("#chat").children.length > 30) $("#chat").firstChild.remove();
    scrollBottom();
  }
  function scrollBottom() {
    if (!$("#tab-talk").classList.contains("active")) return;
    requestAnimationFrame(() => window.scrollTo({ top: document.documentElement.scrollHeight, behavior: "smooth" }));
  }

  // ---------------------------------------------------------------- pending card
  function renderCard(res) {
    const card = $("#card");
    const p = res && res.pending;
    S.state = res ? res.state : "idle";
    if (!p) { card.innerHTML = ""; return; }

    if (p.kind === "choose") {
      card.innerHTML = `<div class="receipt"><header><span class="who">${t("which_one")}</span></header>
        <div class="body">${p.options.map((o) => `<button class="ghost option-btn" data-say="${o.n}">
          <span>${o.n}. ${esc(o.label)}</span>${balHTML(o.balance)}</button>`).join("")}
          <button class="ghost option-btn" data-say="naya">${t("new_customer")}</button></div></div>`;
      bindSay(card); return scrollBottom();
    }
    if (p.kind === "confirm_undo" || p.kind === "confirm_fix" || p.kind === "fix_wait") {
      const tg = p.target;
      const title = p.kind === "confirm_undo" ? t("undo_title") : t("fix_title");
      card.innerHTML = `<div class="receipt"><header><span class="who">${title}</span><span class="pill ${tg.type}">#${tg.id}</span></header>
        <div class="body"><div class="item-line">${esc(tg.customer_name || t("cash"))} — ${inr(tg.amount)} ${esc(typeLabel(tg.type))}</div>
        ${p.entry ? `<div class="bal-line">→ <b>${esc(p.entry.customer_label || t("cash"))} — ${inr(p.entry.amount)} ${esc(typeLabel(p.entry.type))}</b></div>` : ""}
        <div class="asking">${t("no_erase")}</div></div>
        ${p.kind === "fix_wait" ? "" : `<div class="actions"><button class="yes" data-say="haan">${t("yes")}</button><button class="no" data-say="nahi">${t("no")}</button></div>`}</div>`;
      return bindSay(card);
    }
    const e = p.entry;
    const type = e.type || "unknown";
    const conf = Math.round((e.confidence || 0) * 100);
    const nc = e.new_customer;
    const who = e.customer_label || (nc && nc.name) || (type === "sale" ? t("walkin") : t("name_q"));
    const itemTxt = [e.quantity != null ? `${e.quantity} ${e.unit || ""}` : "", e.item || ""].join(" ").trim();
    let input = "";
    if (S.state === "ask_phone") {
      input = `<form class="inline-input" data-kind="phone"><input inputmode="numeric" maxlength="12" placeholder="98765 43210" aria-label="Mobile number">
        <button class="ghost" type="submit">✓</button><button class="ghost" type="button" data-say="chhodo">${t("skip")}</button></form>`;
    } else if (S.state === "ask_nickname") {
      input = `<form class="inline-input" data-kind="nick"><input maxlength="30" placeholder="${esc(t("nick_ph"))}" aria-label="Nickname">
        <button class="ghost" type="submit">✓</button><button class="ghost" type="button" data-say="chhodo">${t("skip")}</button></form>`;
    }
    const askMap = {
      customer: t("ask_customer"), amount: t("ask_amount"), type: t("ask_type"),
      ask_phone: t("ask_phone"), ask_nickname: t("ask_nick"), overpay: t("ask_overpay"), phone_dup: t("ask_dup"),
    };
    const asking = askMap[p.asking] || askMap[S.state];
    const confirmBtns = S.state === "confirm" || S.state === "overpay" || S.state === "phone_dup";
    card.innerHTML = `<div class="receipt">
      <header><span class="who">${esc(who)}${nc ? `<span class="tag-new">${t("new_account")}</span>` : ""}</span>
        <span class="pill ${type}">${esc(typeLabel(type))}</span></header>
      <div class="body">
        <div class="amount-big ${e.amount == null ? "missing" : ""}">${e.amount == null ? t("amount_q") : inr(e.amount)}</div>
        ${itemTxt ? `<div class="item-line">${esc(itemTxt)}</div>` : ""}
        ${e.customer_id || nc ? `<div class="bal-line">${t("balance")}: ${balHTML(e.old_balance)} <span class="arrow">→</span> ${balHTML(e.new_balance)}</div>` : ""}
        <div class="conf ${conf < 70 ? "low" : ""}"><i style="width:${conf}%"></i></div>
        <div class="conf-label">${t("confidence")} ${conf}%</div>
        ${asking && !confirmBtns ? `<div class="asking">${esc(asking)}</div>` : ""}
      </div>
      ${input}
      ${confirmBtns ? `<div class="actions"><button class="yes" data-say="haan">${t("yes_ok")}</button>
        <button class="no" data-say="nahi">${t("no_edit")}</button><button data-say="cancel">${t("cancel")}</button></div>`
        : `<div class="actions"><button data-say="cancel">${t("cancel")}</button></div>`}
    </div>`;
    bindSay(card);
    scrollBottom();
    const firstInput = card.querySelector("form.inline-input input");
    if (firstInput && !S.handsFree) firstInput.focus();
    card.querySelectorAll("form.inline-input").forEach((f) => f.addEventListener("submit", (ev) => {
      ev.preventDefault();
      const v = f.querySelector("input").value.trim();
      if (v) send(v, { typed: true });
    }));
  }
  function bindSay(root) {
    root.querySelectorAll("[data-say]").forEach((b) => b.addEventListener("click", () => send(b.dataset.say, { typed: true, button: true })));
  }

  // ---------------------------------------------------------------- send utterance
  async function send(text, opts = {}) {
    if (S.busy) return;
    stopSpeaking();
    const clean = (text || "").trim();
    addMsg("user", clean || t("heard_nothing"), { typed: opts.typed });
    setMic("busy");
    S.busy = true;
    try {
      const res = await api("/api/utterance", {
        method: "POST",
        body: JSON.stringify({ session_id: S.sid, text: clean, lang: S.lang, lang_hint: S.lang }),
      });
      addMsg("bot", res.reply.text, { reply: res.reply, lang: res.reply.lang });
      renderCard(res);
      $("#parsed").textContent = res.parsed ? JSON.stringify(pickParsed(res.parsed), null, 2) : "—";
      handleAction(res.action);
      if (res.changed) refreshAll(true);
      S.busy = false;
      setMic("idle");
      await speak(res.reply);
      if (S.handsFree && res.state !== "idle" && !opts.noAuto) startListening();
    } catch (e) {
      S.busy = false; setMic("idle");
      toast(t("err_server") + " " + e.message);
    }
  }
  function pickParsed(p) {
    const keys = ["intent", "customer", "item", "quantity", "unit", "amount", "type", "language", "confidence", "source"];
    return Object.fromEntries(keys.map((k) => [k, p[k] ?? null]));
  }
  function handleAction(a) {
    if (!a) return;
    if (a.type === "open_form") openForm(a.prefill);
    else if (a.type === "reminder") openCustomer(a.customer_id, true);
    else if (a.type === "show_tab" && a.tab === "remind") showTab("remind");
    else if (a.type === "show_customer") flash("#totalDue");
  }

  // ---------------------------------------------------------------- speech out
  function stopSpeaking() {
    try { window.speechSynthesis && speechSynthesis.cancel(); } catch { /* */ }
    if (S.audio) { S.audio.pause(); S.audio = null; }
    if (S.speaking) { S.speaking = false; setMic("idle"); }
  }
  function speak(reply) {
    if (!S.speakOn || !reply || !reply.speak) return Promise.resolve();
    S.speaking = true; setMic("speaking");
    const done = () => { if (S.speaking) { S.speaking = false; setMic("idle"); } };
    if (S.features.server_tts) {
      return fetch("/api/tts", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text: reply.speak, lang: reply.lang }) })
        .then((r) => { if (!r.ok) throw new Error("tts"); return r.blob(); })
        .then((blob) => new Promise((resolve) => {
          const a = new Audio(URL.createObjectURL(blob)); S.audio = a;
          a.onended = a.onerror = () => { done(); resolve(); };
          a.play().catch(() => { done(); resolve(); });
        }))
        .catch(() => browserSpeak(reply).then(done));
    }
    return browserSpeak(reply).then(done);
  }
  function browserSpeak(reply) {
    return new Promise((resolve) => {
      if (!window.speechSynthesis) return resolve();
      const u = new SpeechSynthesisUtterance(reply.speak);
      const bcp = LANG_BCP[reply.lang] || "hi-IN";
      u.lang = bcp; u.rate = 1.0;
      const v = findVoice(bcp);
      if (v) u.voice = v;
      else warnNoVoice(reply.lang);
      let finished = false;
      const fin = () => { if (!finished) { finished = true; resolve(); } };
      u.onend = fin; u.onerror = fin;
      setTimeout(fin, Math.min(20000, 1500 + reply.speak.length * 90)); // Chrome sometimes never fires onend
      speechSynthesis.speak(u);
    });
  }

  function loadVoices() {
    try { S.voices = window.speechSynthesis ? speechSynthesis.getVoices() : []; } catch { S.voices = []; }
  }
  function findVoice(bcp) {
    if (!S.voices.length) loadVoices();
    const norm = (l) => (l || "").replace("_", "-").toLowerCase();
    const want = bcp.toLowerCase(), base = want.slice(0, 2);
    return S.voices.find((x) => norm(x.lang) === want) || S.voices.find((x) => norm(x.lang).startsWith(base + "-")) ||
      S.voices.find((x) => norm(x.lang) === base) || null;
  }
  const warned = new Set();
  function warnNoVoice(lang) {
    // Without a matching voice the browser would read Tamil/Hindi text with an English voice (or stay silent).
    if (S.features.server_tts || warned.has(lang) || !S.voices.length) return;
    warned.add(lang);
    const L = LANGS.find((x) => x.code === lang);
    toast(t("no_voice", { lang: L ? L.native : lang }));
  }
  if (window.speechSynthesis) speechSynthesis.addEventListener?.("voiceschanged", loadVoices);

  // ---------------------------------------------------------------- language
  function applyI18n() {
    document.documentElement.lang = uiLang();
    document.title = t("app_name") === "Khata Vaani" ? "Khata Vaani" : `${t("app_name")} · Khata Vaani`;
    $$("[data-i18n]").forEach((el) => { el.textContent = t(el.dataset.i18n); });
    $$("[data-i18n-ph]").forEach((el) => { el.placeholder = t(el.dataset.i18nPh); });
    const L = LANGS.find((x) => x.code === S.lang);
    $("#langBtnText").textContent = L ? L.native : "भाषा";
    setMic(S.listening ? "listening" : "idle");
    renderEngine();
  }
  function openLangPicker(firstRun) {
    $("#langGrid").innerHTML = LANGS.map((L) => `<button class="lang-card ${L.code === S.lang ? "selected" : ""}"
        data-code="${L.code}" ${L.ready ? "" : "disabled"} lang="${L.code}">
        <span class="native">${esc(L.native)}</span><span class="eng">${esc(L.english)}</span>
        ${L.ready ? `<span class="sample">${esc(L.sample)}</span>` : ""}
        ${L.beta ? `<span class="tag">${esc((I18N[L.code] || I18N.en).beta)}</span>` : ""}
        ${L.ready ? "" : `<span class="tag">${esc(t("soon"))}</span>`}</button>`).join("");
    $("#langGrid").querySelectorAll(".lang-card:not([disabled])").forEach((b) =>
      b.addEventListener("click", () => chooseLanguage(b.dataset.code)));
    $("#langClose").hidden = !!firstRun;
    const dlg = $("#langSheet");
    dlg.dataset.firstRun = firstRun ? "1" : "";
    if (!dlg.open) dlg.showModal();
  }
  $("#langSheet").addEventListener("cancel", (e) => { if ($("#langSheet").dataset.firstRun) e.preventDefault(); });
  async function chooseLanguage(code) {
    const changed = code !== S.lang;
    S.lang = code;
    store.set("bk_lang", code);
    $("#langSheet").close();
    if ($("#settingsSheet").open) $("#settingsSheet").close();
    stopListening(); stopSpeaking();
    applyI18n();
    refreshAll();
    if (!changed && $("#chat").children.length) return;
    addMsg("sys", t("lang_set"));
    try {
      const w = await api(`/api/welcome?lang=${code}`);
      addMsg("bot", w.text, { reply: w });
      loadVoices();
      speak(w);   // this click is a user gesture, so the browser allows speech now
    } catch { /* */ }
  }
  $("#langBtn").addEventListener("click", () => openLangPicker(false));
  $("#settingsLang").addEventListener("click", () => openLangPicker(false));

  // ---------------------------------------------------------------- speech in
  function speechLang() {
    return LANG_BCP[S.lang] || "hi-IN";
  }
  function setMic(mode) {
    const m = $("#mic");
    m.classList.remove("listening", "busy", "speaking");
    if (mode !== "idle") m.classList.add(mode);
    $("#micHint").textContent = {
      idle: t("mic_idle"), listening: t("mic_listening"), busy: t("mic_busy"), speaking: t("mic_speaking"),
    }[mode] || "";
  }
  function startListening() {
    if (S.listening || S.busy) return;
    stopSpeaking();
    if (S.features.server_stt && window.MediaRecorder && navigator.mediaDevices) return recordForServer();
    if (SR) return browserListen();
    toast(t("no_sr"));
  }
  function stopListening() {
    if (S.rec) { try { S.rec.stop(); } catch { /* */ } }
    if (S.media && S.media.state === "recording") S.media.stop();
  }
  function browserListen() {
    const rec = new SR();
    S.rec = rec; S.listening = true; setMic("listening");
    rec.lang = speechLang(); rec.interimResults = true; rec.maxAlternatives = 1; rec.continuous = false;
    let finalText = "", errored = false;
    rec.onresult = (ev) => {
      let interim = "";
      for (let i = ev.resultIndex; i < ev.results.length; i++) {
        const r = ev.results[i];
        if (r.isFinal) finalText += r[0].transcript; else interim += r[0].transcript;
      }
      $("#live").textContent = (finalText + " " + interim).trim();
    };
    rec.onerror = (ev) => {
      if (ev.error === "not-allowed" || ev.error === "service-not-allowed") { errored = true; toast(t("mic_perm")); }
      else if (ev.error === "network") { errored = true; toast(t("sr_network")); }
      else if (ev.error === "language-not-supported") { errored = true; toast(t("sr_lang")); }
    };
    rec.onend = () => {
      S.listening = false; S.rec = null; setMic("idle"); $("#live").textContent = "";
      if (errored) return;
      send(finalText.trim(), { noAuto: !finalText.trim() });
    };
    try { rec.start(); } catch { S.listening = false; setMic("idle"); }
  }
  async function recordForServer() {
    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
    } catch { toast(t("mic_perm")); return; }
    const mime = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg"].find((m) => MediaRecorder.isTypeSupported && MediaRecorder.isTypeSupported(m)) || "";
    const media = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
    const chunks = [];
    S.media = media; S.listening = true; setMic("listening");
    $("#live").textContent = "🎙 …";
    // simple voice-activity detection: stop after ~1.2 s of silence once speech started
    const ctx = new (window.AudioContext || window.webkitAudioContext)();
    const src = ctx.createMediaStreamSource(stream);
    const an = ctx.createAnalyser(); an.fftSize = 1024; src.connect(an);
    const buf = new Uint8Array(an.fftSize);
    const t0 = performance.now();
    let spoke = false, lastLoud = t0;
    const tick = () => {
      if (media.state !== "recording") return;
      an.getByteTimeDomainData(buf);
      let sum = 0; for (const v of buf) { const x = (v - 128) / 128; sum += x * x; }
      const rms = Math.sqrt(sum / buf.length), now = performance.now();
      if (rms > 0.04) { spoke = true; lastLoud = now; }
      if ((spoke && now - lastLoud > 1200) || (!spoke && now - t0 > 6000) || now - t0 > 15000) media.stop();
      else requestAnimationFrame(tick);
    };
    media.ondataavailable = (e) => e.data.size && chunks.push(e.data);
    media.onstop = async () => {
      stream.getTracks().forEach((t) => t.stop()); ctx.close();
      S.listening = false; S.media = null; $("#live").textContent = "";
      if (!spoke) { setMic("idle"); return send("", { noAuto: true }); }
      setMic("busy");
      const blob = new Blob(chunks, { type: media.mimeType || "audio/webm" });
      const fd = new FormData();
      fd.append("audio", blob, "speech." + (blob.type.includes("mp4") ? "m4a" : blob.type.includes("ogg") ? "ogg" : "webm"));
      fd.append("lang", S.lang || "");
      try {
        const r = await api("/api/stt", { method: "POST", body: fd });
        setMic("idle");
        send(r.transcript || "");
      } catch (e) {
        setMic("idle");
        toast(t("stt_fallback"));
        S.features.server_stt = false; renderEngine();
        if (SR) browserListen();
      }
    };
    media.start();
    requestAnimationFrame(tick);
  }

  // ---------------------------------------------------------------- data views
  async function refreshAll(flashIt) {
    try {
      const [sum, custs, rems, ents] = await Promise.all([api("/api/summary"), api("/api/customers"), api("/api/reminders"), api("/api/entries?limit=80")]);
      S.customers = custs;
      $("#totalDue").textContent = inr(sum.total_outstanding);
      $("#owingCount").textContent = `${sum.customers_owing} ${t("customers_n")}`;
      $("#todayGiven").textContent = inr(sum.today_given);
      $("#todayRecv").textContent = inr(sum.today_received);
      if (flashIt) flash(".summary");
      renderCustomers(custs); renderReminders(rems); renderEntries(ents);
    } catch (e) { toast(t("load_err") + " " + e.message); }
  }
  function flash(sel) { const el = $(sel); if (!el) return; el.classList.remove("flash"); void el.offsetWidth; el.classList.add("flash"); }
  function renderCustomers(list) {
    const ul = $("#custList");
    if (!list.length) { ul.innerHTML = `<li class="empty">${t("no_customers")}</li>`; return; }
    ul.innerHTML = list.map((c) => `<li class="row clickable" data-cid="${c.id}">
      <div><div class="name">${esc(c.name)}${c.nickname ? ` <span class="muted">(${esc(c.nickname)})</span>` : ""}${c.verified ? "" : ' <span class="tag-new">naya</span>'}</div>
      <div class="sub">${c.phone ? "📱 " + esc(c.phone.slice(0, 5) + " " + c.phone.slice(5)) : t("no_phone")} · ${esc((LANGS.find((x) => x.code === c.lang) || {}).native || c.lang)}${c.last_at ? " · " + when(c.last_at) : ""}</div></div>
      ${balHTML(c.balance)}</li>`).join("");
    ul.querySelectorAll("[data-cid]").forEach((li) => li.addEventListener("click", () => openCustomer(+li.dataset.cid)));
  }
  function renderReminders(list) {
    $("#remindCount").textContent = list.length || "";
    const ul = $("#remindList");
    if (!list.length) { ul.innerHTML = `<li class="empty">${t("nobody_owes")}</li>`; return; }
    ul.innerHTML = list.map((r) => `<li class="row remind-card">
      <div style="display:flex;justify-content:space-between"><span class="name">${esc(r.label)}</span>${balHTML(r.balance)}</div>
      <div class="msgprev ${r.lang === "ta" ? "ta" : ""}">${esc(r.message)}</div>
      <div class="btns"><a class="wa" href="${esc(r.whatsapp_url)}" target="_blank" rel="noopener">${t("wa_send")}</a>
      <button class="ghost" data-copy="${esc(r.message)}">${t("copy")}</button></div>
      ${r.phone ? "" : `<div class="sub">${t("no_phone_wa")}</div>`}</li>`).join("");
    ul.querySelectorAll("[data-copy]").forEach((b) => b.addEventListener("click", () => {
      navigator.clipboard && navigator.clipboard.writeText(b.dataset.copy).then(() => toast(t("copied")), () => toast(t("copy_fail")));
    }));
  }
  function renderEntries(list) {
    const ul = $("#entryList");
    if (!list.length) { ul.innerHTML = `<li class="empty">${t("no_entries")}</li>`; return; }
    ul.innerHTML = list.map((e) => {
      const cls = e.type === "reversal" ? "reversal" : e.reversed_by ? "reversed" : "";
      const note = e.type === "reversal" ? t("reverses", { id: e.reverses_id }) : e.reversed_by ? t("reversed_by", { id: e.reversed_by }) : "";
      const sign = e.effect > 0 ? "+" : e.effect < 0 ? "−" : "";
      return `<li class="row ${cls}"><div>
        <div class="name">#${e.id} · ${esc(e.customer_name || t("cash"))}${e.customer_nickname ? ` (${esc(e.customer_nickname)})` : ""}</div>
        <div class="sub">${esc(typeLabel(e.type))}${e.quantity != null ? " · " + e.quantity + " " + esc(e.unit || "") : ""}${e.item ? " " + esc(e.item) : ""} · ${when(e.created_at)} ${note ? "· " + note : ""}</div>
        ${e.transcript ? `<div class="quote">“${esc(e.transcript)}”</div>` : ""}</div>
        <span class="amt ${e.effect > 0 ? "due" : e.effect < 0 ? "adv" : "zero"}">${sign}${inr(e.amount)}</span></li>`;
    }).join("");
  }
  async function openCustomer(cid, reminderFirst) {
    try {
      const d = await api(`/api/customers/${cid}`);
      const c = d.customer, r = d.reminder;
      $("#custBody").innerHTML = `<div class="cust-head"><h2>${esc(c.label)}</h2>${balHTML(c.balance)}
        <div class="sub muted">${c.phone ? "📱 " + esc(c.phone) : t("no_phone")}</div></div>
        ${c.balance > 0 ? `<div class="remind-card"><div class="msgprev ${r.lang === "ta" ? "ta" : ""}">${esc(r.message)}</div></div>` : ""}
        <div class="cust-actions">
          ${c.balance > 0 ? `<a class="wa" href="${esc(r.whatsapp_url)}" target="_blank" rel="noopener">${t("wa_reminder")}</a>` : ""}
          <button class="ghost" id="editPhone">${c.phone ? t("change_phone") : t("add_phone")}</button>
        </div>
        <ul class="list ledger">${d.entries.map((e) => `<li class="row ${e.type === "reversal" ? "reversal" : e.reversed_by ? "reversed" : ""}">
          <div><div class="name">${esc(typeLabel(e.type))}${e.item ? " · " + esc(e.item) : ""}</div><div class="sub">#${e.id} · ${when(e.created_at)}</div></div>
          <span class="amt ${e.effect > 0 ? "due" : e.effect < 0 ? "adv" : "zero"}">${e.effect > 0 ? "+" : e.effect < 0 ? "−" : ""}${inr(e.amount)}</span></li>`).join("") || `<li class="empty">${t("no_entries")}</li>`}</ul>`;
      $("#editPhone").addEventListener("click", async () => {
        const v = (prompt(t("phone_prompt"), c.phone || "") || "").replace(/\D/g, "");
        if (!v) return;
        if (!/^[6-9]\d{9}$/.test(v)) return toast(t("phone_bad"));
        try { await api(`/api/customers/${cid}`, { method: "PATCH", body: JSON.stringify({ phone: v }) }); toast(t("phone_saved")); openCustomer(cid); refreshAll(); }
        catch (e) { toast(e.message); }
      });
      const dlg = $("#custSheet");
      if (!dlg.open) dlg.showModal();
      if (reminderFirst) dlg.querySelector(".wa")?.focus();
    } catch (e) { toast(e.message); }
  }

  // ---------------------------------------------------------------- manual form (fallback)
  function openForm(prefill) {
    const sel = $("#mCust");
    sel.innerHTML = `<option value="">${t("cash_choose")}</option>` +
      S.customers.map((c) => `<option value="${c.id}">${esc(c.label)}</option>`).join("") + `<option value="new">${t("new_customer")}</option>`;
    $("#mNewBox").hidden = true;
    $("#manualForm").reset();
    if (prefill) {
      if (prefill.customer_id) sel.value = String(prefill.customer_id);
      else if (prefill.new_customer) { sel.value = "new"; $("#mNewBox").hidden = false; $("#mName").value = prefill.new_customer.name || ""; }
      if (prefill.amount) $("#mAmount").value = prefill.amount;
      if (prefill.item) $("#mItem").value = prefill.item;
      if (prefill.quantity != null) $("#mQty").value = prefill.quantity;
      if (prefill.unit) $("#mUnit").value = prefill.unit;
      if (prefill.type) { const r = document.querySelector(`input[name=mType][value=${prefill.type}]`); if (r) r.checked = true; }
    }
    $("#formSheet").showModal();
  }
  $("#mCust").addEventListener("change", (e) => { $("#mNewBox").hidden = e.target.value !== "new"; });
  $("#manualForm").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const cv = $("#mCust").value;
    const body = {
      type: document.querySelector("input[name=mType]:checked").value,
      amount: parseFloat($("#mAmount").value),
      customer_id: cv && cv !== "new" ? +cv : null,
      new_name: cv === "new" ? $("#mName").value.trim() || null : null,
      phone: cv === "new" ? ($("#mPhone").value.trim() || null) : null,
      item: $("#mItem").value.trim() || null,
      quantity: $("#mQty").value ? parseFloat($("#mQty").value) : null,
      unit: $("#mUnit").value || null,
      lang: S.lang || "hi",
    };
    try {
      const r = await api("/api/entries", { method: "POST", body: JSON.stringify(body) });
      $("#formSheet").close();
      addMsg("sys", `${t("form_saved")} #${r.entry.id} ${inr(r.entry.amount)}`);
      refreshAll(true);
    } catch (e) { toast(e.message); }
  });
  $("#addManual").addEventListener("click", () => openForm(null));

  // ---------------------------------------------------------------- tabs, chips, settings
  function showTab(name) {
    $$(".tab-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
    $$(".tab").forEach((t) => t.classList.toggle("active", t.id === "tab-" + name));
  }
  $$(".tab-btn").forEach((b) => b.addEventListener("click", () => showTab(b.dataset.tab)));
  function renderEngine() {
    const L = LANGS.find((x) => x.code === S.lang);
    const stt = S.features.server_stt ? "Sarvam STT" : SR ? `browser STT (${speechLang()})` : "typing only";
    const nlu = S.features.llm ? `rules + ${S.features.llm_model}` : "built-in parser";
    $("#engine").textContent = `${L ? L.native : ""} · ${stt} · ${nlu}`;
  }
  $("#settingsBtn").addEventListener("click", () => {
    const f = S.features;
    $("#statusBox").innerHTML = [
      [t("st_stt"), f.server_stt ? "Sarvam (server)" : SR ? t("browser_keyless") : t("unavailable"), f.server_stt],
      [t("st_tts"), f.server_tts ? "Sarvam Bulbul" : t("browser_voice"), f.server_tts],
      [t("st_nlu"), f.llm ? `${t("rules_llm")} (${f.llm_model})` : t("rules_only"), f.llm],
    ].map(([k, v, ok]) => `<div>${k}: <b class="${ok ? "ok" : "off"}">${esc(v)}</b></div>`).join("");
    $("#settingsSheet").showModal();
  });
  [["#handsFree", "handsFree", "bk_handsfree"], ["#speakOn", "speakOn", "bk_speak"], ["#showJson", "showJson", "bk_json"]].forEach(([sel, key, sk]) => {
    const el = $(sel); el.checked = S[key];
    el.addEventListener("change", () => { S[key] = el.checked; store.set(sk, el.checked); $("#debugBox").hidden = !S.showJson; });
  });
  $("#resetDemo").addEventListener("click", async () => {
    if (!confirm(t("reset_q"))) return;
    try { await api("/api/demo/reset", { method: "POST" }); $("#chat").innerHTML = ""; renderCard(null); refreshAll(true); toast(t("reset_done")); $("#settingsSheet").close(); }
    catch (e) { toast(e.message); }
  });

  // ---------------------------------------------------------------- input wiring
  $("#mic").addEventListener("click", () => {
    if (S.speaking) { stopSpeaking(); return startListening(); }
    if (S.listening) return stopListening();
    startListening();
  });
  $("#typeForm").addEventListener("submit", (ev) => {
    ev.preventDefault();
    const v = $("#typeIn").value.trim();
    if (!v) return;
    $("#typeIn").value = "";
    send(v, { typed: true, noAuto: true });
    $("#typeIn").focus(); // ready for the next dictation, no click needed
  });

  // Wispr Flow (or any dictation app) drops a whole sentence into the box at once.
  // Detect that burst and send it after a short pause: the shopkeeper only speaks,
  // no click and no Enter. Normal key-by-key typing is never auto-sent.
  let autoSendTimer = null, recent = [];
  $("#typeIn").addEventListener("input", (ev) => {
    clearTimeout(autoSendTimer);
    const now = ev.timeStamp || performance.now();
    recent = recent.filter((r) => now - r.t < 300);
    recent.push({ t: now, n: (ev.data || "").length || 1 });
    const burstChars = recent.reduce((a, r) => a + r.n, 0);
    const dictated = ev.inputType === "insertFromPaste" || ev.inputType === "insertReplacementText"
      || (ev.data && ev.data.length > 2) || burstChars >= 6;
    if (!dictated) return;
    const fire = () => {
      if (S.busy) { autoSendTimer = setTimeout(fire, 400); return; }
      if ($("#typeIn").value.trim()) $("#typeForm").requestSubmit();
    };
    autoSendTimer = setTimeout(fire, 900);
  });
  document.addEventListener("keydown", (e) => {
    if (e.code === "Space" && e.target === document.body) { e.preventDefault(); $("#mic").click(); }
  });

  // ---------------------------------------------------------------- boot
  (async function init() {
    $("#debugBox").hidden = !S.showJson;
    loadVoices();
    applyI18n();
    try {
      const h = await api("/api/health");
      S.features = h.features || {};
      $("#shop").textContent = h.shop;
      if (!h.demo_mode) $("#resetDemo").hidden = true;
    } catch { toast(t("no_connect")); }
    renderEngine();
    refreshAll();
    if (!S.lang) return openLangPicker(true);   // first visit: the shopkeeper picks a language before anything else
    try { const w = await api(`/api/welcome?lang=${S.lang}`); addMsg("bot", w.text, { reply: w }); } catch { /* */ }
  })();
})();
