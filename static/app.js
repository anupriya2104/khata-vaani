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
    handsFree: store.get("bk_handsfree", true), always: store.get("bk_always", true), loop: false, silent: 0, speakOn: store.get("bk_speak", true), showJson: store.get("bk_json", false),
  };
  store.set("bk_sid", S.sid);

  const LANG_BCP = { hi: "hi-IN", en: "en-IN", ta: "ta-IN", mr: "mr-IN", bn: "bn-IN", te: "hi-IN", kn: "hi-IN" };  // te/kn beta: Hindi recogniser (takes Hinglish, writes English words too)
  const LANGS = window.BK_LANGS;
  const I18N = window.BK_I18N;
  const uiLang = () => (I18N[S.lang] ? S.lang : "en");
  const t = (k, vars) => {
    const ul = uiLang();
    let v = (I18N[ul] || {})[k] ?? ((ul === "ta" || ul === "bn" || ul === "te" || ul === "kn") ? I18N.en[k] : undefined) ?? I18N.hi[k] ?? k;
    if (vars) for (const [a, b] of Object.entries(vars)) v = v.replace("{" + a + "}", b);
    // English: "1 days" -> "1 day", "from 1 customers" -> "from 1 customer"
    if (ul === "en" && vars && +vars.n === 1) v = v.replace(/\b1 (day|customer|item|entrie|packet|reminder|bill)s\b/g, (m, w) => "1 " + (w === "entrie" ? "entry" : w));
    // Marathi joins the ending to a name: "सुनीता ला" -> "सुनीताला"
    if (ul === "mr" && vars) v = v.replace(/([\u0900-\u094F]) (ला|ना|चे|ची|चा|च्या|कडून|कडे|ने)(?=[\s,.?!।]|$)/g, "$1$2");
    return v;
  };
  const typeLabel = (type) => t("type_" + (type || "unknown"));

  // ---------------------------------------------------------------- names in Roman letters on the English screen
  // A customer typed in Hindi ("सुनीता") reads "Sunita" when the app is in English. Messages to customers (text
  // boxes) and the language cards keep their own script.
  const DV = {
    v: { "अ": "a", "आ": "a", "इ": "i", "ई": "i", "उ": "u", "ऊ": "u", "ऋ": "ri", "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au", "ऑ": "o" },
    m: { "ा": "a", "ि": "i", "ी": "i", "ु": "u", "ू": "u", "ृ": "ri", "े": "e", "ै": "ai", "ो": "o", "ौ": "au", "ॉ": "o", "ॅ": "e" },
    c: { "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "n", "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "n", "ट": "t",
      "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n", "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n", "प": "p", "फ": "ph",
      "ब": "b", "भ": "bh", "म": "m", "य": "y", "र": "r", "ल": "l", "व": "v", "श": "sh", "ष": "sh", "स": "s", "ह": "h", "ळ": "l",
      "क़": "q", "ख़": "kh", "ग़": "g", "ज़": "z", "ड़": "d", "ढ़": "rh", "फ़": "f" },
  };
  function latinWord(w) {
    let out = "", inh = false;
    for (const ch of w.normalize("NFC")) {
      if (DV.c[ch]) { out += DV.c[ch] + "a"; inh = true; }
      else if (DV.m[ch] !== undefined) { if (inh) out = out.slice(0, -1); out += DV.m[ch]; inh = false; }
      else if (ch === "्") { if (inh) out = out.slice(0, -1); inh = false; }
      else if (DV.v[ch]) { out += DV.v[ch]; inh = false; }
      else if (ch === "ं" || ch === "ँ") { out += "n"; inh = false; }
      else if (ch === "ः") { out += "h"; inh = false; }
      else if (ch === "़") { /* nukta */ }
      else { out += ch; inh = false; }
    }
    if (inh && out.length > 1) out = out.slice(0, -1);    // Hindi drops the last "a": सुनीता -> Sunita, रमेश -> Ramesh
    return out.charAt(0).toUpperCase() + out.slice(1);
  }
  const latin = (s) => String(s).replace(/[\u0900-\u0963\u0966-\u097F]+/g, latinWord);
  // the opening animation spells the name "Khata Vaani" itself: it is the brand, never re-written
  const KEEP_SCRIPT = "textarea, input, [contenteditable], #langSheet, .lang-card, .msgprev, #voiceChip, #kvIntro, .brand, .set-foot, script, style";
  function latinTree(root) {
    if (uiLang() !== "en" || !root) return;
    const walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    const todo = [];
    for (let n = walk.nextNode(); n; n = walk.nextNode()) {
      if (/[\u0900-\u0963\u0966-\u097F]/.test(n.nodeValue) && !(n.parentElement && n.parentElement.closest(KEEP_SCRIPT))) todo.push(n);
    }
    todo.forEach((n) => { const v = latin(n.nodeValue); if (v !== n.nodeValue) n.nodeValue = v; });
  }
  new MutationObserver((muts) => {
    if (uiLang() !== "en") return;
    for (const m of muts) {
      if (m.type === "characterData") latinTree(m.target.parentElement);
      else m.addedNodes.forEach((n) => latinTree(n.nodeType === 3 ? n.parentElement : n));
    }
  }).observe(document.body, { childList: true, subtree: true, characterData: true });
  const catLabel = (c) => { const v = t("cat_" + c); return v === "cat_" + c ? c : v; };
  // promise dates: "15 Dec, Tue" in the shop's language
  const fmtDate = (iso) => {
    try {
      const L = (window.BK_LANGS || []).find((x) => x.code === S.lang);
      // "-u-nu-latn": plain digits (11), as on every other number in the app, not Marathi / Bengali ones (११)
      return new Date(iso + "T00:00:00").toLocaleDateString(((L && L.bcp) || "en-IN") + "-u-nu-latn", { day: "numeric", month: "long", weekday: "short" });
    } catch { return iso; }
  };
  const todayISO = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
  function vaadaTag(pr) {
    if (!pr) return "";
    const txt = pr.status === "due_today" ? `🤝 ${t("v_today")}` : pr.status === "missed" ? `⚠ ${t("v_missed")} · ${fmtDate(pr.due)}`
      : `🤝 ${t("v_by", { date: fmtDate(pr.due) })}`;
    return `<span class="vtag ${pr.status}">${esc(txt)}</span>`;
  }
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
    // the app's own language for dates ("4 December" / "4 డిసెంబర్"), not the mic's: Telugu / Kannada listen with
    // the Hindi recogniser but must not show Hindi dates
    const loc = (S.lang || "hi") + "-IN-u-nu-latn";
    return sameDay ? d.toLocaleTimeString(loc, { hour: "numeric", minute: "2-digit" })
      : d.toLocaleDateString(loc, { day: "numeric", month: "long" });
  }
  // message previews: show a short link label instead of a long raw URL
  const prevMsg = (m) => esc(m).replace(/https?:\/\/\S+/g, "🔗");
  // settings: the developer section (speech engine lines, JSON, demo reset) is hidden from shopkeepers.
  // It opens with ?debug=1, or by tapping the "सेटिंग" title 5 times (for us before a demo).
  (() => {
    const show = () => { const d = $("#setDev"); if (d) d.hidden = false; };
    if (new URLSearchParams(location.search).has("debug")) show();
    let n = 0, tm;
    $("#setTitle")?.addEventListener("click", () => {
      clearTimeout(tm); tm = setTimeout(() => { n = 0; }, 1500);
      if (++n >= 5) { n = 0; show(); toast("🛠"); }
    });
  })();
  // the round mic on the other tabs steps aside while a list scrolls, so it never sits on an amount
  let scrollT;
  window.addEventListener("scroll", () => {
    document.body.classList.add("scrolling");
    clearTimeout(scrollT); scrollT = setTimeout(() => document.body.classList.remove("scrolling"), 700);
  }, { passive: true });
  // in-app input sheet instead of the browser's prompt() ("...onrender.com says")
  function askValue(title, { numeric = false, value = "" } = {}) {
    return new Promise((resolve) => {
      const dlg = $("#askSheet"), inp = $("#askIn");
      $("#askTitle").textContent = title;
      inp.value = value || ""; inp.placeholder = numeric ? "₹" : t("ask_ph");
      inp.inputMode = numeric ? "decimal" : "text"; inp.type = numeric ? "tel" : "text";
      let done = false;
      const finish = (v) => { if (done) return; done = true; if (dlg.open) dlg.close(); resolve(v); };
      $("#askForm").onsubmit = (e) => { e.preventDefault(); finish(inp.value.trim()); };
      $("#askNo").onclick = () => finish(null);
      dlg.onclose = () => finish(null);
      dlg.showModal(); setTimeout(() => inp.focus(), 50);
    });
  }
  const askNumber = async (title, value) => {
    const v = await askValue(title, { numeric: true, value });
    if (v == null) return null;
    const n = parseFloat(v.replace(/[^\d.]/g, "")); return n >= 0 ? n : null;
  };
  let toastT;
  function toast(msg) {
    const t = $("#toast"); t.textContent = msg; t.classList.add("show");
    clearTimeout(toastT); toastT = setTimeout(() => t.classList.remove("show"), 3200);
  }
  // The free server sleeps when nobody uses it. While it wakes (30-50 s) a read gets the host's "loading" page or
  // no answer: reads wait and try again, with one quiet note, instead of failing. Writes are never repeated.
  const WAKE_TRIES = 25;
  let wakeNoted = 0;
  function wakingNote() {
    if (Date.now() - wakeNoted < 15000) return;
    wakeNoted = Date.now();
    try { toast(t("server_waking")); } catch { /* toast not ready yet */ }
  }
  async function api(path, opts = {}, tries = 0) {
    const read = !opts.method || opts.method === "GET";
    let r;
    try {
      r = await fetch(path, {
        ...opts,
        // the app's language goes with every request: reminders are written in the shop's language
        headers: Object.assign({ "X-KV-Lang": S.lang || "" },
          opts.body && !(opts.body instanceof FormData) ? { "Content-Type": "application/json" } : {}),
      });
    } catch (err) {
      if (read && tries < WAKE_TRIES && navigator.onLine !== false) { wakingNote(); await new Promise((ok) => setTimeout(ok, 2000)); return api(path, opts, tries + 1); }
      // mark it: only THIS (the request never reached the server) may send a sentence to the offline notebook
      try { err.offline = true; } catch { /* */ }
      throw err;
    }
    let data = null;
    try { data = await r.json(); } catch { /* non-json */ }
    const hostPage = r.ok && data === null && /text\/html/.test(r.headers.get("Content-Type") || "");
    if (read && tries < WAKE_TRIES && (hostPage || r.status === 502 || r.status === 503 || r.status === 504)) {
      wakingNote(); await new Promise((ok) => setTimeout(ok, 2000)); return api(path, opts, tries + 1);
    }
    if (r.status === 401) { location.replace("/login"); throw new Error("login required"); }   // session ended
    if (r.status === 423) { showLock(); const e = new Error(t("pin_enter")); e.status = 423; throw e; }   // PIN lock
    if (!r.ok) {
      const firstErr = data && data.errors ? Object.values(data.errors)[0] : null;
      const e = new Error(firstErr ? t("pe_" + firstErr) : (data && (data.detail || data.error)) || r.statusText);
      e.status = r.status; e.data = data; throw e;
    }
    return data;
  }

  // ---------------------------------------------------------------- chat
  function addMsg(kind, text, extra = {}) {
    const el = document.createElement("div");
    el.className = `msg ${kind}${extra.typed ? " typed" : ""}${extra.lang === "ta" ? " ta" : ""}${extra.greet ? " greet" : ""}`;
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
    return el;
  }
  // something heard in hands-free that was not taken: a faded bubble of what was heard + what to say first
  function addIgnored(heard) {
    const el = document.createElement("div");
    el.className = "msg heard-off";
    const q = document.createElement("span"); q.className = "heard-q"; q.textContent = heard;
    const tag = document.createElement("span"); tag.className = "wake-tag";
    tag.innerHTML = `👂 ${esc(t("wake_tag")).replace(/'([^']+)'|‘([^’]+)’/, (m, a, b) => `<b>${a || b}</b>`)}`;
    el.append(q, tag);
    $("#chat").appendChild(el);
    while ($("#chat").children.length > 30) $("#chat").firstChild.remove();
    scrollBottom();
  }
  function scrollBottom() {
    if (!$("#tab-talk").classList.contains("active")) return;
    requestAnimationFrame(() => {
      // "सबको याद दिलाओ" opens the reminders right after the reply: that page starts at its top, not its bottom
      if (!$("#tab-talk").classList.contains("active")) return;
      // while the home screen (big "दबाइए और बोलिए") is showing, stay at the top: the greeting behind it is hidden
      const hero = $("#hero");
      if (hero && getComputedStyle(hero).display !== "none") return window.scrollTo({ top: 0 });
      window.scrollTo({ top: document.documentElement.scrollHeight, behavior: "smooth" });
    });
  }

  // ---------------------------------------------------------------- pending card
  function renderCard(res) {
    const card = $("#card");
    const p = res && res.pending;
    S.state = res ? res.state : "idle";
    if (!p) { card.innerHTML = ""; return; }
    if (document.body.dataset.tab !== "talk") showTab("talk");   // a question to answer is never hidden on another tab
    if (p.kind === "bill") return renderBillCard(p);
    if (p.kind === "offer_remind") {
      const d = p.summary;
      const txList = (d.transactions || []).length ? txListHTML(d.transactions) : "";
      $("#card").innerHTML = `<div class="receipt">${dayCardHTML(d)}<div class="body">${txList}</div>
        <div class="actions close-actions"><button class="yes" data-say="okay">✓ ${t("close_ok")}</button>
        ${d.overdue.length ? `<button data-say="yaad dilao">📲 ${t("remind_these", { n: d.overdue.length })}</button>` : ""}
        <button data-say="mujhe whatsapp karo">${t("wa_me")}</button><button class="no" data-say="nahi">${t("close_not_yet")}</button></div></div>`;
      bindTxFilters($("#card"));
      // one tap is enough: after "okay" the buttons go quiet so a double tap cannot close twice
      $("#card").querySelectorAll(".close-actions [data-say]").forEach((btn) => btn.addEventListener("click", () => {
        if (btn.disabled) return;
        if (btn.dataset.say === "okay") $("#card").querySelectorAll(".close-actions button").forEach((x) => { x.disabled = true; });
        send(btn.dataset.say, { typed: true, button: true, label: btnLabel(btn) });
      }));
      scrollBottom(); return;
    }
    if (p.kind === "offer_receipt") {
      $("#card").innerHTML = `<div class="receipt"><div class="body"><div class="asking">${esc(t("receipt_q", { name: p.label }))}</div></div>
        <div class="actions"><button class="yes" data-say="haan bhejo">${t("receipt_yes")}</button><button class="no" data-say="nahi">${t("receipt_no")}</button></div></div>`;
      bindSay($("#card")); scrollBottom(); return;
    }
    if (p.kind === "stock") return renderStockCard(p);
    if (p.kind === "supplier") return renderSupCard(p);
    if (p.kind === "confirm_void") return renderVoidCard(p);
    if (p.kind === "vaada") return renderVaadaCard(p);
    if (p.kind === "multi") return renderMultiCard(p);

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
    const g = e.guard;
    const gText = !g ? "" : g.scope === "default" ? t("g_big")
      : t(g.scope === "shop" ? "g_range_shop" : "g_range", { range: `${inr(g.lo)}–${inr(g.hi)}` });
    const confirmBtns = S.state === "confirm" || S.state === "overpay" || S.state === "phone_dup";
    card.innerHTML = `<div class="receipt">
      <header><span class="who">${esc(who)}${nc ? `<span class="tag-new">${t("new_account")}</span>` : ""}</span>
        <span class="pill ${type}">${esc(typeLabel(type))}</span></header>
      <div class="body">
        <div class="amount-big ${e.amount == null ? "missing" : ""}${g ? " unusual" : ""}">${e.amount == null ? t("amount_q") : inr(e.amount)}</div>
        ${gText ? `<div class="guard" role="alert">${esc(gText)}</div>` : ""}
        ${e.limit ? `<div class="guard limit" role="alert">${esc(t("lim_over", { limit: inr(e.limit.limit), new: inr(e.limit.new) }))}</div>` : ""}
        ${itemTxt ? `<div class="item-line">${esc(itemTxt)}</div>` : ""}
        ${e.customer_id || nc ? `<div class="bal-line">${t("balance")}: ${balHTML(e.old_balance)} <span class="arrow">→</span> ${balHTML(e.new_balance)}</div>` : ""}
        ${conf < 70 ? `<div class="conf low"><i style="width:${conf}%"></i></div>
        <div class="conf-label">${t("confidence")} ${conf}%</div>` : ""}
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
  // ---------------------------------------------------------------- bill & stock cards
  const UNIT_T = (u) => t("u_" + u) === "u_" + u ? (u || "") : t("u_" + u);
  const qtyTxt = (q, u) => (q == null ? "" : `${+(+q).toFixed(3)} ${UNIT_T(u)}`.trim());
  function lineRows(lines) {
    return lines.map((l) => {
      const each = l.qty && l.amount != null && l.qty !== 1 ? ` × ${inr(+(l.amount / l.qty).toFixed(2))}` : "";
      const rate = (qtyTxt(l.qty, l.unit) || "") + (qtyTxt(l.qty, l.unit) ? each : "")
        + (l.auto_each && !l.price_said && l.amount != null ? ` · ${t("saved_price")}` : "");
      const warn = [l.need === "amount" ? `✎ ${t("say_price")}` : l.need === "qty" ? `✎ ${t("say_qty")}` : "",
        l.short ? `⚠ ${t("stock_short")}` : "",
        l.guard ? t("g_line", { p: `${inr(l.guard.usual_each)}/${UNIT_T(l.unit) || "1"}` }) : ""].filter(Boolean).join(" · ");
      return `<tr><td class="n">${l.n}</td><td><div>${esc(l.name)}</div>${rate ? `<div class="sub">${esc(rate)}</div>` : ""}
        ${warn ? `<div class="warn">${esc(warn)}</div>` : ""}</td><td class="r">${l.amount == null ? `<span class="warn">₹ ?</span>` : inr(l.amount)}</td></tr>`;
    }).join("");
  }
  function choiceBtns(ch) {
    if (!ch) return "";
    return `<div class="asking">${t("which_item")}</div>` + ch.options.map((o) => `<button class="ghost option-btn" data-say="${o.n}">
      <span>${o.n}. ${esc(o.label)}</span><span class="muted">${esc(qtyTxt(o.stock, o.unit))}</span></button>`).join("");
  }
  function payLine(p) {
    const pay = p.pay;
    if (!pay || pay.paid == null) return "";
    const due = Math.round((p.total - pay.paid) * 100) / 100;
    if (due <= 0) return `<div class="pay-line">✓ ${pay.method === "upi" ? t("paid_upi") : t("paid_cash")}</div>`;
    const who = esc(pay.customer_label || "?");
    const bal = pay.customer_id ? ` · ${t("balance")} ${inr(pay.old_balance)} → ${inr(pay.new_balance)}` : "";
    return `<div class="pay-line due">${pay.paid ? `${inr(pay.paid)} ${pay.method === "upi" ? "UPI" : t("cash")} + ` : ""}${inr(due)} ${t("on_khata")} ${who}${bal}</div>`;
  }
  function renderBillCard(p) {
    const st = p.stage;
    const cust = p.pay && p.pay.customer_label;
    let actions = "";
    if (st === "bill_ask") {
      const need = (p.lines.find((l) => l.need) || {}).need;
      actions = `<form class="inline-input" data-kind="price"><input inputmode="decimal" placeholder="${need === "qty" ? esc(t("say_qty")) : "₹"}" aria-label="Amount">
        <button class="ghost" type="submit">✓</button><button class="ghost" type="button" data-say="bill cancel" aria-label="${esc(t("cancel"))}">✕</button></form>`;
    } else if (st === "bill") {
      actions = `<div class="actions"><button class="yes" data-say="bas">${t("bill_done")}</button><button data-say="bill cancel">${t("cancel")}</button></div>`;
    } else if (st === "bill_pay") {
      actions = `<div class="actions pay-btns"><button class="cashb" data-say="nakad">💵 ${t("cash")}</button>
        <button class="upib" data-say="upi">📱 UPI</button>
        <button class="udhb" data-say="${cust ? "haan" : "udhaar"}">📒 ${t("udhaar")}${cust ? " · " + esc(cust) : ""}</button></div>
        <div class="cust-pick"><select id="billCust"><option value="">${t("pick_khata")}</option>
        ${S.customers.map((c) => `<option value="${esc(c.label)}">${esc(c.label)} · ${inr(c.balance)}</option>`).join("")}</select>
        <button class="ghost" data-say="bill cancel" aria-label="${esc(t("cancel"))}">✕</button></div>`;
    } else if (st === "bill_confirm") {
      actions = `<div class="actions"><button class="yes" data-say="haan">${t("save_bill")}</button>
        <button class="no" data-say="nahi">${t("no_edit")}</button><button data-say="bill cancel">${t("cancel")}</button></div>`;
    } else if (st === "bill_customer") {
      actions = `<div class="body">${(p.options || []).map((o) => `<button class="ghost option-btn" data-say="${o.n}">
        <span>${o.n}. ${esc(o.label)}</span>${balHTML(o.balance)}</button>`).join("")}</div>`;
    }
    const now = new Date();
    $("#card").innerHTML = `<div class="receipt bill">
      <header><span class="who">🧾 ${t("bill")}${cust ? " · " + esc(cust) : ""}</span><span class="pill bill">${p.lines.length} ${p.lines.length === 1 && uiLang() === "en" ? "item" : t("items")}</span></header>
      <div class="body"><div class="bill-meta">${esc($("#shop").textContent)} · ${now.toLocaleDateString("en-IN")} ${now.toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" })}</div>
        ${p.lines.length ? `<table class="bill-lines">${lineRows(p.lines)}</table>` : `<div class="asking">${t("bill_empty_hint")}</div>`}
        <div class="bill-total"><span>${t("total")}</span><b>${inr(p.total)}</b></div>
        ${payLine(p)}
        ${st === "bill_choose" ? choiceBtns(p.choice) : ""}
      </div>${actions}</div>`;
    bindSay($("#card"));
    $("#card").querySelectorAll("form.inline-input").forEach((f) => f.addEventListener("submit", (ev) => {
      ev.preventDefault();
      const v = f.querySelector("input").value.trim();
      if (v) send(v, { typed: true });
    }));
    const sel = $("#billCust");
    if (sel) sel.addEventListener("change", () => { if (sel.value) send(`${sel.value} ke khate mein`, { typed: true, button: true }); });
    scrollBottom();
  }
  // a supplier entry waiting for "हाँ": goods on a supplier's bill, or a payment to a supplier
  function renderSupCard(p) {
    const row = (k, v, cls) => `<div class="item-line"><span>${esc(k)}</span> <b class="${cls || ""}">${v}</b></div>`;
    let body = "";
    if (p.what === "pay") {
      body = row(t("sup_paid"), inr(p.amount), "pos") + row(t("sup_total_h"), `${inr(Math.max(p.before, 0))} → ${inr(Math.max(p.after, 0))}`);
    } else {
      body = p.lines.map((l) => `<div class="item-line"><b>${esc(l.name)}</b> +${esc(qtyTxt(l.qty, l.unit))}
        <span class="muted">→ ${esc(qtyTxt(l.stock_before + l.qty, l.unit))}</span></div>`).join("");
      if (p.ask_bill) body += `<form class="inline-input sup-billq"><input type="number" inputmode="decimal" min="1" placeholder="${esc(t("sup_bill"))} ₹" aria-label="${esc(t("sup_bill"))}"><button class="ghost">✓</button></form>`;
      if (p.bill) body += row(t("sup_bill"), inr(p.bill)) + (p.paid ? row(t("sup_paid"), inr(p.paid), "pos") : "")
        + (p.owe ? row(t("sup_owe"), inr(p.owe), "debt") : "") + (p.due && p.owe ? row("⏰", esc(t("sup_due_on", { d: fmtDate(p.due) }))) : "");
    }
    const bq = () => { const f = $("#card .sup-billq"); if (f) f.addEventListener("submit", (ev) => { ev.preventDefault(); const v = f.querySelector("input").value.trim(); if (v) send(`${v} baaki`, { typed: true }); }); };
    setTimeout(bq, 0);
    $("#card").innerHTML = `<div class="receipt"><header><span class="who">🚚 ${esc(p.name)}${p.new ? ` <small>(${esc(t("sup_new"))})</small>` : ""}</span>
      <span class="pill stock">${p.what === "pay" ? "−" : "+"}</span></header><div class="body">${body}</div>
      <div class="actions"><button class="yes" data-say="haan">${t("yes_ok")}</button><button class="no" data-say="cancel">${t("cancel")}</button></div></div>`;
    bindSay($("#card")); scrollBottom();
  }
  function renderStockCard(p) {
    // goods going out as damaged ("2 Maggi खराब") show minus and the reason, never "स्टॉक आया +2"
    const dmg = !!p.damage;
    const head = dmg ? `<span class="who">${esc(t("dmg_h"))}</span><span class="pill credit_given">−</span>`
      : `<span class="who">📦 ${t("stock_in")}</span><span class="pill stock">+</span>`;
    const line = (l) => dmg
      ? `<b>${esc(l.name)}</b> −${esc(qtyTxt(l.qty, l.unit))} <span class="muted">(${esc(t("dmg_" + (l.reason || "spoiled")))})
         → ${esc(qtyTxt(Math.max((l.stock_before || 0) - l.qty, 0), l.unit))}</span>`
      : `<b>${esc(l.name)}</b> +${esc(qtyTxt(l.qty, l.unit))}
        <span class="muted">→ ${esc(qtyTxt(l.stock_before + l.qty, l.unit))}</span>${l.cost ? ` · ${inr(l.cost)}` : ""}`;
    $("#card").innerHTML = `<div class="receipt${dmg ? " damage" : ""}"><header>${head}</header>
      <div class="body">${p.lines.map((l) => `<div class="item-line">${line(l)}</div>`).join("")}
        ${choiceBtns(p.choice)}</div>
      ${p.choice ? "" : `<div class="actions"><button class="yes" data-say="haan">${t("yes_ok")}</button><button class="no" data-say="cancel">${t("cancel")}</button></div>`}</div>`;
    bindSay($("#card")); scrollBottom();
  }
  // several entries said in one sentence: one card, one "yes"
  function renderMultiCard(p) {
    const card = $("#card");
    const rows = p.lines.map((l, i) => {
      const sign = l.type === "credit_given" ? "+" : l.type === "credit_received" ? "−" : "";
      const cls = l.type === "credit_given" ? "given" : l.type === "credit_received" ? "got" : "unknown";
      const g = l.guard ? (l.guard.scope === "default" ? t("g_big")
        : t("g_range", { range: `${inr(l.guard.lo)}–${inr(l.guard.hi)}` })) : "";
      return `<li class="mline ${l.choosing ? "choosing" : ""}">
        <span class="mnum">${i + 1}</span>
        <span class="mname">${esc(l.label || "?")}${l.new ? ` <span class="tag-new">${esc(t("new_account"))}</span>` : ""}
          <small>${l.type ? esc(typeLabel(l.type)) : `<b class="mq">${esc(t("m_type_q"))}</b>`}</small>
          ${g ? `<small class="mguard">${esc(g)}</small>` : ""}${l.limit ? `<small class="mguard">${esc(t("lim_tag"))}</small>` : ""}</span>
        <span class="mamt ${cls}">${sign}${inr(l.amount)}</span></li>`;
    }).join("");
    let actions;
    if (p.stage === "multi_confirm") {
      actions = `<button class="yes" data-say="haan">${t("yes_ok")}</button>
        <button class="no" data-say="nahi">${t("no_edit")}</button><button data-say="cancel">${t("cancel")}</button>`;
    } else if (p.stage === "multi_ask_type") {
      actions = `<button class="yes" data-say="udhaar">${esc(typeLabel("credit_given"))}</button>
        <button class="yes alt" data-say="jama">${esc(typeLabel("credit_received"))}</button><button data-say="cancel">${t("cancel")}</button>`;
    } else {
      actions = (p.options || []).map((o, i) => `<button data-say="${i + 1}">${i + 1}. ${esc(o.label)}</button>`).join("")
        + `<button data-say="cancel">${t("cancel")}</button>`;
    }
    card.innerHTML = `<div class="receipt multi-card"><header><span class="who">🧾 ${esc(t("m_title", { n: p.lines.length }))}</span>
        <span class="pill">${esc(t("m_one_yes"))}</span></header>
      <ul class="mlist">${rows}</ul>
      <div class="mtotal">${p.given ? `<span class="given">${esc(typeLabel("credit_given"))} +${inr(p.given)}</span>` : ""}
        ${p.received ? `<span class="got">${esc(typeLabel("credit_received"))} −${inr(p.received)}</span>` : ""}</div>
      <div class="actions">${actions}</div></div>`;
    bindSay(card);
    scrollBottom();
  }
  function renderVaadaCard(p) {
    const card = $("#card");
    const cancel = p.stage === "vaada_cancel" && p.cancel;
    const amount = cancel ? p.cancel.amount : p.amount, due = cancel ? p.cancel.due : p.due;
    const confirm = p.stage === "vaada_confirm" || cancel;
    card.innerHTML = `<div class="receipt vaada-card"><header><span class="who">🤝 ${esc(p.customer_label || t("name_q"))}</span>
        <span class="pill vaada">${esc(cancel ? t("v_remove_q") : t("v_title"))}</span></header>
      <div class="body">
        <div class="amount-big ${amount == null ? "missing" : ""}">${amount == null ? "—" : inr(amount)}</div>
        <div class="item-line">${due ? esc(t("v_by", { date: fmtDate(due) })) : `<span class="asking">${esc(t("v_when_q"))}</span>`}</div>
        ${p.balance != null && !cancel ? `<div class="bal-line">${t("balance")}: ${balHTML(p.balance)}</div>` : ""}
        ${p.old && !cancel ? `<div class="sub">${esc(t("v_replaces"))}: ${esc(fmtDate(p.old.due))}, ${inr(p.old.amount)}</div>` : ""}
        ${p.record && p.record.total ? `<div class="sub vrec">${esc(t("v_record", { kept: p.record.kept, total: p.record.total }))}</div>` : ""}
      </div>
      ${confirm ? `<div class="actions"><button class="yes" data-say="haan">${t("yes_ok")}</button>
        <button class="no" data-say="nahi">${t("no_edit")}</button><button data-say="cancel">${t("cancel")}</button></div>`
        : `<div class="actions"><button data-say="cancel">${t("cancel")}</button></div>`}
    </div>`;
    bindSay(card);
    scrollBottom();
  }
  function renderVoidCard(p) {
    const b = p.bill;
    $("#card").innerHTML = `<div class="receipt"><header><span class="who">${t("void_title")}</span><span class="pill bill">#${b.no || b.id}</span></header>
      <div class="body"><table class="bill-lines">${lineRows(b.lines.map((l, i) => ({ ...l, n: i + 1 })))}</table>
      <div class="bill-total"><span>${t("total")}</span><b>${inr(b.total)}</b></div><div class="asking">${t("void_note")}</div></div>
      <div class="actions"><button class="yes" data-say="haan">${t("yes")}</button><button class="no" data-say="nahi">${t("no")}</button></div></div>`;
    bindSay($("#card"));
  }
  // the WhatsApp copy of a bill: shop, GSTIN, number and date, one line an item with its rate, total, payment,
  // and the link to the PDF invoice
  function billText(b) {
    const lines = b.lines.map((l, i) => {
      const rate = l.qty ? ` (${qtyTxt(l.qty, l.unit)}${l.qty !== 1 ? " × " + inr(+(l.amount / l.qty).toFixed(2)) : ""})` : "";
      return `${i + 1}. ${l.name}${rate} = ${inr(l.amount)}`;
    });
    const who = b.customer_label || "";
    const pay = b.due > 0 ? (b.paid ? `${inr(b.paid)} ${b.method === "upi" ? "UPI" : t("cash")}, ${inr(b.due)} ${t("on_khata")} ${who}` : `${inr(b.due)} ${t("on_khata")} ${who}`)
      : (b.method === "upi" ? t("paid_upi") : t("paid_cash"));
    const d = new Date(b.created_at);
    const head = [`🧾 *${S.shop ? S.shop.shop_name : $("#shop").textContent}*`,
      S.shop && S.shop.gstin ? `GSTIN: ${S.shop.gstin}` : "",
      `${t("bill")} #${b.no || b.id} · ${d.toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" })}`].filter(Boolean);
    const gst = S.shop && S.shop.gstin ? `\n🛡 ${t("gst_bill", { g: S.shop.gstin, u: gstVerifyUrl() })}` : "";
    return `${head.join("\n").replace(/\nGSTIN: [0-9A-Z]+/, "")}\n\n${lines.join("\n")}\n\n*${t("total")}: ${inr(b.total)}*\n${pay}${gst}`
      + (b.invoice_url ? `\n\n📄 ${t("inv_link")}: ${b.invoice_url}` : "") + `\n\n${t("thanks")}`;
  }
  // the PDF invoice as a file, fetched once when the bill appears, so a tap can share it at once
  // (a phone allows the share sheet only right after the tap; a slow download first would lose it)
  function invoiceFile(b) {
    if (!b._pdf) {
      b._pdf = fetch(`/api/bills/${b.id}/invoice.pdf`, { credentials: "same-origin" })
        .then((r) => (r.ok ? r.blob() : Promise.reject(new Error("pdf"))))
        .then((blob) => new File([blob], `bill-${b.no || b.id}.pdf`, { type: "application/pdf" }))
        .catch(() => { b._pdf = null; return null; });
    }
    return b._pdf;
  }
  function canShareFile(file) {
    try { return !!(file && navigator.canShare && navigator.canShare({ files: [file] })); } catch (e) { return false; }
  }
  // WhatsApp with the PDF attached: the phone's share sheet sends the PDF with the bill text as its caption
  // (pick WhatsApp, then the customer). Where files cannot be shared (most laptops), the WhatsApp text with the
  // PDF link opens instead, straight to the customer's chat when their number is saved.
  async function shareBillWhatsApp(b, phone) {
    const file = await invoiceFile(b);
    if (canShareFile(file)) {
      try {
        await navigator.share({ files: [file], text: billText(b), title: `${t("bill")} #${b.no || b.id}` });
        return;
      } catch (e) { if (e && e.name === "AbortError") return; }
    }
    window.open(WA(phone, billText(b)), "_blank", "noopener");
  }
  // the PDF invoice alone: shared as a file where the phone can, else opened
  async function shareInvoice(b) {
    const file = await invoiceFile(b);
    if (canShareFile(file)) {
      try { await navigator.share({ files: [file], title: `${t("bill")} #${b.no || b.id}` }); return; }
      catch (e) { if (e && e.name === "AbortError") return; }
    }
    window.open(`/api/bills/${b.id}/invoice.pdf`, "_blank", "noopener");
  }
  function addReceipt(b) {
    const el = document.createElement("div");
    el.className = "msg bot receipt-msg";
    el.textContent = billText(b);
    const c = S.customers.find((x) => x.id === b.customer_id);
    const phone = c && c.phone ? c.phone : "";
    invoiceFile(b);                                   // start the PDF download now
    const a = document.createElement("a");
    a.className = "wa"; a.target = "_blank"; a.rel = "noopener";
    a.href = WA(phone, billText(b));                  // still a link: long-press / no JavaScript keeps working
    a.textContent = t("share_bill");
    a.addEventListener("click", (e) => {
      if (!navigator.canShare) return;                // laptop: the plain WhatsApp link
      e.preventDefault();
      shareBillWhatsApp(b, phone);
    });
    el.appendChild(document.createElement("br")); el.appendChild(a);
    const pdfBtn = document.createElement("button");
    pdfBtn.className = "ghost pdf-btn"; pdfBtn.type = "button"; pdfBtn.textContent = t("inv_pdf");
    pdfBtn.addEventListener("click", () => shareInvoice(b));
    el.appendChild(pdfBtn);
    $("#chat").appendChild(el); scrollBottom();
  }

  function bindSay(root) {
    root.querySelectorAll("[data-say]").forEach((b) => b.addEventListener("click", () =>
      send(b.dataset.say, { typed: true, button: true, label: btnLabel(b) })));
  }

  // the words on a button (or its label when it is only a sign like ✕), to show as the shopkeeper's message
  function btnLabel(b) {
    const txt = (b.textContent || "").replace(/\s+/g, " ").trim();
    return /[\p{L}\p{N}]/u.test(txt) ? txt : (b.getAttribute("aria-label") || "");
  }

  // ---------------------------------------------------------------- send utterance
  async function send(text, opts = {}) {
    lastInput = Date.now();
    if (S.busy) return;
    stopSpeaking();
    const clean = (text || "").trim();
    if (!opts.fromQueue && clean && navigator.onLine === false) return offlineKeep(clean, opts);
    // a button shows what it says on it, in the shop's language, not the command it sends ("bill cancel")
    const mine = addMsg("user", opts.label || clean || t("heard_nothing"), { typed: opts.typed });
    setMic("busy");
    S.busy = true;
    try {
      const res = await api("/api/utterance", {
        method: "POST",
        body: JSON.stringify({ session_id: S.sid, text: clean, lang: S.lang, lang_hint: S.lang, button: !!opts.button }),
      });
      // speech slips are fixed on the server ("सऊदी" -> "सौ दिए"): show what was understood, not the slip
      if (!opts.typed && res.heard && res.heard !== clean) mine.textContent = res.heard;
      addMsg("bot", res.reply.text, { reply: res.reply, lang: res.reply.lang });
      renderCard(res);
      $("#parsed").textContent = res.parsed ? JSON.stringify(pickParsed(res.parsed), null, 2) : "—";
      handleAction(res.action);
      if (res.changed) refreshAll(true);
      S.busy = false;
      setMic("idle");
      S.prevReply = S.lastReply;                     // an echo can be of the reply before this one too
      S.lastReply = { words: echoWords(res.reply.speak || res.reply.text), at: 0 };
      await speak(res.reply);
      S.lastReply.at = Date.now();
      S.qState = res.state || "idle";               // what the app is waiting for now, whichever way it was asked
      // offline notebook: once this one is settled (saved, changed or cancelled), the next saved line comes up
      if (S.qState === "idle" && offQ().length && navigator.onLine !== false) setTimeout(offlineNext, 900);
      if (S.loop && (!opts.typed || opts.button)) {   // a card button answers like a spoken word: go on listening
        S.silent = 0;
        S.awake = res.state && res.state !== "idle" ? ANSWER_WINDOW : 0;
        if (wakeOn()) keepSession();                 // the conversation goes on: next sentence needs no name
        S.lastWake = Date.now();
        return setTimeout(() => { if (S.loop && !S.busy) startListening(); }, 250);
      }
      if (S.handsFree && res.state !== "idle" && !opts.noAuto) startListening();
    } catch (e) {
      S.busy = false; pauseLoop(); setMic("idle");
      // the network dropped while sending a new sentence: keep it in the notebook instead of losing it
      // (only when the request itself failed: an error after the server answered - a voice, a card - used to
      // land here too, and the sentence the server had already taken was kept and sent again: saved twice)
      if (!opts.fromQueue && !opts.button && clean && (S.qState || "idle") === "idle" && e && e.offline) {
        mine.remove();
        return offlineKeep(clean, opts);
      }
      toast(t("err_server") + " " + e.message);
    }
  }

  // ---------------------------------------------------------------- offline notebook
  // No internet in the shop: what the shopkeeper types (or dictates with Wispr Flow) is kept on this phone with
  // the time. When the internet is back each line goes to the server ONE at a time and comes back as the usual
  // read-back card: nothing is written to the khata without the shopkeeper's "हाँ", same as always.
  const OFF_KEY = "kv_offline_q";
  const offQ = () => store.get(OFF_KEY, []) || [];
  const offSet = (q) => { store.set(OFF_KEY, q); renderOffline(); };
  function offlineKeep(text, opts = {}) {
    if (opts.button || (S.qState || "idle") !== "idle") {
      // an answer to a question ("हाँ") means nothing later on its own: ask again once online
      toast(t("off_wait"));
      return;
    }
    const at = new Date().toISOString();
    offSet([...offQ(), { text, lang: S.lang, at }]);
    addMsg("user", text, { typed: true });
    addMsg("bot", t("off_saved"), { reply: { text: t("off_saved"), speak: t("off_saved_say"), lang: S.lang } });
    speak({ text: t("off_saved"), speak: t("off_saved_say"), lang: S.lang });
    scrollBottom();
  }
  function offlineNext() {
    if (S.busy || navigator.onLine === false || (S.qState || "idle") !== "idle") return;
    const q = offQ();
    if (!q.length) return;
    const [item, ...rest] = q;
    offSet(rest);
    const tm = new Date(item.at).toLocaleTimeString(((window.BK_LANGS || []).find((x) => x.code === S.lang) || {}).bcp || "en-IN",
      { hour: "numeric", minute: "2-digit" });
    send(item.text, { typed: true, fromQueue: true, label: `📴 ${item.text} · ${tm}` });
  }
  function renderOffline() {
    const b = $("#offBanner");
    if (!b) return;
    const n = offQ().length, off = navigator.onLine === false;
    b.hidden = !off && !n;
    b.classList.toggle("syncing", !off && !!n);
    b.textContent = off ? (n ? t("off_banner_n", { n }) : t("off_banner")) : t("off_back", { n });
  }
  window.addEventListener("offline", () => { renderOffline(); pauseLoop(); stopListening(); });
  window.addEventListener("online", () => {
    renderOffline();
    if (offQ().length) { toast(t("off_back", { n: offQ().length })); setTimeout(offlineNext, 1200); }
    refreshAll();
  });
  // ---------------------------------------------------------------- wake word "खाता वाणी"
  // In a shop many people talk. While listening hands-free the app acts only on a sentence that starts with
  // the app's name ("खाता वाणी, रमेश को 50 उधार"); everything else is ignored without a word. Right after the app
  // asks something ("सही है?") the answer is taken without the name for a few seconds. With no "खाता वाणी" for
  // 2 minutes the mic sleeps (battery, privacy); one tap wakes it.
  // Chrome spells the name many ways: "खाता वाणी", "खटवानी", "खटाबरी", "कथा वाणी", "khatavani", "khata vani"…
  // first part: खाता/खटा/खट/खाट/कथा/काता (+ Latin kha-ta / khat), second: वाणी/वानी/बानी/बरी/वनी (+ vani/wani/bani)
  const BARE_WAKE = /^\s*(?:वाणी|वानी|बानी|वाणि|vani|vaani|wani)[\s,.!।:-]+/i;
  const MIS_WAKE = /^\s*(?:(?:खाता|काता|खता)\s*)?(?:भवानी|भवाणी|बवानी|भवानि|पवानी|bhavani|bhawani)[\s,.!।:-]+/i;
  const PARTICLE_NEXT = /^(?:को|ने|का|की|के|से|ko|ne|ka|ki|ke|se|ला|ने|चे|ची|चा)(?:\s|$)/i;
  const WAKE_RE = new RegExp("^\\s*(?:(?:ok|okay|hey|hello|arey?|अरे|ओके|हे|हेलो)\\s+)?(?:" + [
    // Khata Vaani, Catawani, Kata Vani, Cut a Vani; English Chrome: Qatar Vani, Katha Bunny, Kata money, Cutter Vani
    "[kcgq]h?[aou]{1,2}r?t+h?[aeou]*[rk]?(?:\\s+(?:a|of))?\\s*-?\\s*[vwbm][aeiou]*h?[aeiou]*[nr]+(?:i|ee|y|e|ie|ey)",
    "(?:ख|खा|का|क|प|पा|गा|ग)(?:ता|त|टा|ट|था|थ|ठा)\\s*-?\\s*(?:वा|व|बा|ब|भा)(?:णी|नी|णि|नि|री|ली|ड़ी|णी)",
    // Chrome also hears the real word "खतौनी" (a land record): खतौनी, खटौनी, कटौनी, खतोनी, khatauni
    "(?:ख|खा|क|का)(?:त|ट|ता|टा)(?:ौ|ो|ाउ|उ|ऊ)न(?:ी|ि)", "[kc]h?a+t+(?:au|ou|o|aw)n+(?:i|ee|y)",
    "(?:খাতা|খাটা|কাতা|খাটো|খতা)\\s*(?:বাণী|বানী|ভানী|বাণি|বানি|মানি)", "(?:காதா|கத்தா|கதா|காத்தா|கட்டா|கத|காத)\\s*(?:வாணி|வானி|பானி|வாணீ)",
  ].join("|") + ")(?=$|[\\s,.!।:-])[\\s,.!।:-]*", "i");
  // without the name, only a real answer to the app's question is taken: a customer's "bhaiya ek Maggi dena"
  // while the app waits for "सही है?" must not change the entry
  const ANSWER_RE = new RegExp("^\\s*(?:" + [
    "haa?n?|haan+|ha+|han|ji+|jee|yes|yeah|ok(?:ay)?|theek|thik|sahi|sab\\s*sahi|nahi+n?|nai|na+|no|mat|galat|badlo|badal|change|cancel|radd?|ruko|bas|done|upi|cash|nakad|naqad|nagad|rokh?|udhaa?r|jama|haanji|likh\\w*|save|don'?t|dont|never|leave|chhod\\w*|rehne|jaane|wrong|correct|right|all\\s*good|not",
    // "cash or UPI?" answered aloud: Chrome writes UPI as "U.P.I.", "you pay", "UBI"; or a wallet's name
    "u\\.?\\s*p\\.?\\s*i\\.?|you\\s*pay|you\\s*p\\.?\\s*i|ubi|upa|up|g\\s*pay|google\\s*pay|phone\\s*pe|phonepe|paytm|online|qr|scan|by\\s+(?:upi|cash)",
    "यूपीए|यू\\.?\\s*पी\\.?\\s*आई|यू\\s*पी\\s*आय|यूपीआय|ऑनलाइन|पेटीएम|फोनपे|फ़ोनपे|गूगल\\s*पे|जीपे|स्कैन",
    "हाँ|हां|हा|जी|ओके|यस|येस|एस|नो|नॉट|राइट|करेक्ट|कैंसल|ठीक|सही|सब\\s*सही|नहीं|नही|ना|मत|गलत|ग़लत|बदलो|बदल|रद्द|रुको|बस|नकद|नगद|कैश|रोख|उधार|जमा|यूपीआई|हो|होय|नको|बरोबर|बरं|लिख\\S*|छोड़\\S*|छोड\\S*|रहने|जाने|हटा\\S*|सब\\s*ठीक|लिहा|राहू|सोडा",
    "ஆமா|ஆம்|சரி|இல்லை|வேண்டாம்|ரத்து|போதும்|ரொக்கம்|கடன்|எழுது\\S*|விடு\\S*",
    "হ্যাঁ|হাঁ|হ্যা|না|ঠিক|বাতিল|ব্যস|নগদ|ধার|লিখ\\S*|ছেড়ে|থাক",
  ].join("|") + ")(?=$|[\\s,.!।?])", "i");
  const WAKE_SLEEP_MS = 120000, ANSWER_WINDOW = 1;
  // an answer is: yes/no/change words; or, when the card offers choices ("Anup या Anu?"), a short reply such as
  // just the name or "दूसरा"; or a short amount ("50", "साठ रुपये") — long sentences still need "खाता वाणी"
  // a correction or a name said in a sentence: "It is Anu's account", "The name should be Anup", "naam Anup hai",
  // "nahi yaar 60 tha", "Ramesh nahi Anup": the question is being answered, in the shopkeeper's own words
  const FIX_RE = /(?:^|[\s,.!?])(?:name|naam|amount|rakam|should|instead|not|wrong|galat|account|khat[ae]|khaate|change|badl\w*|it'?s|it\s+is|nahi|nahin|actually|sorry|नाम|रकम|खात[ाे]|गलत|ग़लत|बदल\S*|नहीं|नही|नाव|নাম|ভুল|பெயர்|தப்பு)(?=$|[\s,.!?।])/i;
  function isAnswer(text) {
    if (ANSWER_RE.test(text)) return true;
    const words = text.trim().split(/\s+/).length;
    if (words <= 8 && (namesCustomer(text) || (FIX_RE.test(text) && (/\p{Nd}/u.test(text) || words <= 6)))) return true;
    if (words <= 3 && $("#card").querySelector('.option-btn, [data-say="1"]')) return true;   // a choice card is open
    // a short amount: "28", "২৮", "௨௮", "अट्ठाईस रुपये", "২৮ টাকা" (any script's digits, or a rupee word)
    return words <= 3 && (/\p{Nd}/u.test(text) || AMOUNT_WORD_RE.test(text));
  }
  // clear replies to an open card, anywhere in a short sentence (not "नहीं" alone: that is everyday talk)
  const CARD_REPLY = /(?:रद्द|कैंसिल|कैंसल|कैन्सल|cancel|radd|हटा\S*|मिटा\S*|रहने\s*दो|छोड़\s*दो|हाँ\s*(?:जी|सही|ठीक|लिख)|हां\s*(?:जी|सही|ठीक|लिख)|सही\s*है|ठीक\s*है|लिख\s*(?:दो|लो|दीजिए|दें)|सेव\s*कर|haan\s*(?:ji|sahi|likh)|sahi\s*hai|theek\s*hai|likh\s*(?:do|lo)|yes\s*(?:it'?s|correct|right|save)|that'?s\s*(?:right|correct)|save\s*it|बरोबर\s*आहे|हो\s*लिहा|রদ্দ|বাতিল|ঠিক\s*আছে|சரி\s*தான்|ரத்து)/i;
  const AMOUNT_WORD_RE = /(?:rupa|rupe|rs\b|₹|रुपय|रुपए|रुपये|रूपये|टाका|টাকা|ரூபா|ரூ\b)/i;
  const wakeOn = () => S.always;
  // A "खाता वाणी" session: after the name, every sentence counts for SESSION_MS after the last one acted on
  // (one customer after another). While the app is asking something, only an answer counts. Outside a session
  // a sentence needs the name; the shopkeeper sees and hears that it was not taken.
  const SESSION_MS = 20000;
  const inSession = () => Date.now() < (S.sessionUntil || 0);
  const keepSession = () => { S.sessionUntil = Date.now() + SESSION_MS; S.lastWake = Date.now(); showWake(); };
  // counts and goods words in any language: "two packets", "दो किलो", "एक पैकेट"
  const ITEM_WORD = /\b(?:one|two|three|four|five|six|seven|eight|nine|ten|dozen|half|packets?|packs?|kilos?|kg|grams?|litres?|liters?|pieces?|bottles?|salt|sugar|oil|milk|atta|flour|rice|dal|tea|soap|biscuits?)\b|एक|दो|तीन|चार|पाँच|पांच|पैकेट|किलो|ग्राम|लीटर|दर्जन|आधा|डेढ़|नमक|चीनी|तेल|दूध|आटा|चावल|दाल|चाय|साबुन|दोन|पाकीट|मीठ|साखर|অর্ধেক|প্যাকেট|কেজি|பாக்கெட்|கிலோ/iu;
  // a word of a product in the shop's stock list ("maggi", "parle", "tata", "मैगी")
  function namesProduct(text) {
    const words = (text || "").toLowerCase().split(/[\s,.।!?]+/).filter((w) => w.length >= 3);
    if (!words.length) return false;
    return (S.products || []).some((p) => {
      const names = `${p.name || ""} ${p.brand || ""} ${p.aliases || ""}`.toLowerCase().split(/[\s,()-]+/).filter((w) => w.length >= 3);
      return names.some((n) => words.includes(n));
    });
  }
  const LOOKS_LIKE_WORK = /\p{Nd}|udh|उधा|उधर|जमा|jama|diy|दिए|दिया|dey|बेच|bech|kharch|खर्च|aaye|आए|आये|गल्ल|galle|gale|बिल|bill|दुकान|dukaan|ধার|টাকা|கடன்|ரூபாய்|याद|yaad|हिसाब|hisa|बाकी|baak|baki|कितन|kitn|स्टॉक|stock|सप्लाय|suppl|लिख|likh|रद्द|cancel|आठवण|बाकी|মনে|বাকি|নিনைவ|நினைவ|மீதி|remind/iu;
  // a known customer's name in the sentence also means it was probably meant for the app
  const namesCustomer = (text) => {
    const low = String(text || "").toLowerCase();
    return (S.customers || []).some((c) => c.name && c.name.length > 2 && low.includes(c.name.toLowerCase()));
  };
  // The phone's speaker is loud: the mic can catch the app's own reply ("ठीक है, रद्द कर दिया") and send it back as
  // if the shopkeeper said it. A sentence of 3+ words made only of the last reply's words, heard within a few
  // seconds of it, is that echo and is dropped.
  const echoWords = (txt) => String(txt || "").toLowerCase().replace(/[^\p{L}\p{M}\p{N}\s]/gu, " ").split(/\s+/).filter(Boolean);
  // Chrome rarely hears the reply word for word ("कुछ सेव नहीं हुआ" came back as "कुछ से नहीं हुआ" and slipped
  // through, then "कुछ" became a new customer): so a heard word also counts when one is the start of the other, and
  // 75% of the words is enough. A short answer ("हाँ सही है", "nahi rehne do") is never an echo, even though its
  // words are in the question ("सही है? 'हाँ' बोलिए").
  function isEcho(text) {
    return echoOf(S.lastReply, text) || echoOf(S.prevReply, text);
  }
  function echoOf(r, text) {
    if (!r || !r.words.length) return false;
    if (r.at && Date.now() - r.at > 12000) return false;             // (at = 0: the reply is still being spoken)
    const heard = echoWords(text);
    if (heard.length < 3) return false;
    if (heard.length <= 4 && ANSWER_RE.test(text)) return false;
    const near = (w) => r.words.some((x) => x === w || (Math.min(x.length, w.length) >= 2 && (x.startsWith(w) || w.startsWith(x))));
    const hit = heard.filter(near).length;
    if (hit / heard.length >= 0.75) { dbg("echo dropped: " + text.slice(0, 40)); return true; }
    return false;
  }
  function deliver(text) {
    dbg("deliver: " + (text || "(empty)").slice(0, 50));
    if (text && isEcho(text)) { S.lastReply = null; return S.loop ? quietTurn(true) : setMic("idle"); }
    let m = text ? text.match(WAKE_RE) : null;
    // the phone often drops "खाता" and writes only "वाणी शर्मा से ...": while waiting for the name, that counts,
    // unless "वाणी" is a customer's name ("वाणी को 200 उधार")
    if (!m && text && S.loop && wakeOn() && !inSession() && !(S.awake > 0)) {
      const b = text.match(BARE_WAKE);
      if (b && !PARTICLE_NEXT.test(text.slice(b[0].length))) m = b;
    }
    // "खाता वाणी" is often heard as one word, "भवानी" / "बवानी": at the start of a sentence that goes on with
    // work, and when no customer is called that, it is the wake word ("भवानी लक्ष्मी को 20 उधार")
    if (!m && text) {
      const b = text.match(MIS_WAKE);
      const known = (S.customers || []).some((c) => /^(?:भवानी|भवाणी|बवानी|bhavani|bhawani)/i.test(c.name || ""));
      if (b && !known && !PARTICLE_NEXT.test(text.slice(b[0].length)) && text.slice(b[0].length).trim()) m = b;
    }
    if (m && !(S.loop && wakeOn())) {                      // hands-free off: the name is just dropped
      const rest = text.slice(m[0].length).trim();
      if (rest) return send(rest);
      return speak({ speak: t("wake_yes"), lang: S.lang }).then(() => startListening());
    }
    if (!(S.loop && wakeOn()) || !text) return send(text, { noAuto: !text });
    if (m) {
      keepSession();
      const rest = text.slice(m[0].length).trim();
      if (rest) { S.awake = 0; return send(rest); }
      S.awake = ANSWER_WINDOW + 1; S.qState = "idle";      // just the name: "जी?" and listen for the command
      setMic("listening");
      return speak({ speak: t("wake_yes"), lang: S.lang }).then(() => { if (S.loop && !S.busy) startListening(); });
    }
    if (S.awake > 1) { S.awake = 0; keepSession(); return send(text); }   // right after a tap or the name alone
    // a card is waiting ("सही है?", "लिख लूँ?") and the shopkeeper answers in a sentence, even after a pause:
    // "इसको कैंसिल करें", "हाँ लिख दो", "सही है भाई" count without the name. Plain chatter still does not.
    if (qOpen() && CARD_REPLY.test(text) && text.trim().split(/\s+/).length <= 7) {
      keepSession(); return send(text);
    }
    // a bill is open: items, amounts and "done" are always for the app ("Starter salt two packets" was dropped)
    if (/^bill/.test(S.qState || "") && (LOOKS_LIKE_WORK.test(text) || ITEM_WORD.test(text) || namesProduct(text)
        || /\b(?:done|dun|that'?s\s+(?:it|all)|bas|बस|cash|upi|nakad|नकद|credit|udhaar|उधार|more|add|another)\b|buil|bild|बिल|हो गया|झाले/iu.test(text))) {
      S.awake = 0; keepSession(); return send(text);
    }
    if (S.awake > 0) {                                     // the app asked something
      if (isAnswer(text)) { S.awake = 0; keepSession(); return send(text); }
      // within the session, the next entry simply goes on unless a real question is open ("सही है?"): an offer
      // ("send a receipt?") or no question at all (right after the name alone) does not block it
      if (inSession() && (!S.qState || S.qState === "idle" || /^offer_/.test(S.qState))) {
        S.awake = 0; keepSession(); return send(text);
      }
      return ignored(text, false);                         // not an answer: the question stays open
    }
    if (inSession()) { keepSession(); return send(text); } // next customer, same session
    return ignored(text, true);
  }
  function ignored(text, hint) {
    const short = text.length > 40 ? text.slice(0, 40) + "…" : text;
    showWake();
    // Customer chatter: just a passing line, nothing kept in the chat.
    if (!(hint && (LOOKS_LIKE_WORK.test(text) || namesCustomer(text)))) {
      $("#live").textContent = "🔇 " + short;
      setTimeout(() => { if ($("#live").textContent === "🔇 " + short) $("#live").textContent = ""; }, 2500);
      return quietTurn(true);
    }
    // Sounds like work for the app: say how to say it, with their own words as the example.
    addIgnored(short);
    if (Date.now() - (S.hintAt || 0) > 15000) {
      S.hintAt = Date.now();
      return speak({ speak: t("wake_hint_s", { s: text.replace(/[।.!?]+$/u, "") }), lang: S.lang }).then(() => quietTurn(true));
    }
    return quietTurn(true);
  }
  // the big "say खाता वाणी" banner: on while hands-free is waiting for the name
  function showWake() {
    const b = $("#wakeBanner");
    if (!b) return;
    b.hidden = !(S.loop && wakeOn() && !inSession() && !(S.awake > 0));
  }
  // ---------------------------------------------------------------- continuous listening
  // One tap starts it: listen -> reply -> listen again. It pauses by itself after ~30 s of silence
  // (4 quiet turns), when the mic is tapped, when the shopkeeper starts typing, or when the app is
  // left; then one tap starts it again. Nothing is sent to the server for a quiet turn.
  const QUIET_TURNS = 4;
  function pauseLoop(note) {
    if (!S.loop) return;
    S.loop = false;
    showWake();
    if (note) toast(t("loop_paused"));
    setMic(S.listening ? "listening" : "idle");
  }
  function quietTurn(ignored) {
    showWake();
    if (wakeOn()) {
      // "any sentence" (right after a tap or the name alone) closes after a quiet turn; an open question
      // ("सही है?") stays answerable until it is answered or the mic sleeps: a pause before "हाँ" is normal
      // (only a turn that began after the tap: a tap near the end of an empty turn must not be undone by it)
      if (!ignored && S.awake > ANSWER_WINDOW && (S.listenAt || 0) > (S.tapAt || 0)) S.awake = ANSWER_WINDOW;
      if (Date.now() - (S.lastWake || 0) > WAKE_SLEEP_MS) { S.awake = 0; pauseLoop(); toast(t("wake_sleep")); return; }
      setMic("idle");
      return setTimeout(() => { if (S.loop && !S.busy && !S.speaking) startListening(); }, 300);
    }
    S.silent += 1;
    if (S.silent >= QUIET_TURNS) { pauseLoop(true); return; }
    setTimeout(() => { if (S.loop && !S.busy && !S.speaking) startListening(); }, 300);
  }
  document.addEventListener("visibilitychange", () => {
    if (document.hidden && S.loop) { pauseLoop(); stopListening(); }
  });
  function pickParsed(p) {
    const keys = ["intent", "customer", "item", "quantity", "unit", "amount", "type", "language", "confidence", "source"];
    return Object.fromEntries(keys.map((k) => [k, p[k] ?? null]));
  }
  function handleAction(a) {
    if (!a) return;
    if (a.type === "open_form") openForm(a.prefill);
    else if (a.type === "reminder") openCustomer(a.customer_id, true);
    else if (a.type === "hisaab_link") openCustomer(a.customer_id, true, "hisaab");
    else if (a.type === "show_tab" && (a.tab === "remind" || a.nav)) showTab(a.tab);   // "सबको याद दिलाओ", "स्टॉक दिखाओ"
    else if (a.type === "open_settings") $("#settingsBtn").click();
    else if (a.type === "open_customer") openCustomer(a.customer_id);
    else if (a.type === "show_customer") flash("#totalDue");
    else if (a.type === "bill_saved") addReceipt(a.bill);
    else if (a.type === "receipt") addEntryReceipt(a.receipt);
    else if (a.type === "remind_list") { showTab("remind"); highlightReminders(a.customer_ids); }
    else if (a.type === "whatsapp_self") addSelfSummary(a);
    else if (a.type === "shop_close") closeShop();
    else if (a.type === "answer") { addAnswerTable(a); if (a.buy) loadBuy(); }
  }
  // khata se poochho: the spoken answer, and a short table under it (numbers come from the server)
  function addAnswerTable(a) {
    if (!a.rows || !a.rows.length) return;
    const el = document.createElement("div");
    el.className = "msg bot answer-table";
    if (a.title) {
      const h = document.createElement("div"); h.className = "answer-title"; h.textContent = a.title; el.appendChild(h);
    }
    const tb = document.createElement("table");
    a.rows.forEach(([k, v]) => {
      const tr = document.createElement("tr");
      const td1 = document.createElement("td"); td1.textContent = k;
      const td2 = document.createElement("td"); td2.textContent = v; td2.className = "num";
      tr.append(td1, td2); tb.appendChild(tr);
    });
    el.appendChild(tb);
    $("#chat").appendChild(el); scrollBottom();
  }

  // ---------------------------------------------------------------- speech out
  function stopSpeaking() {
    S.speechGen = (S.speechGen || 0) + 1;            // ends a sentence-by-sentence reply too
    try { window.speechSynthesis && speechSynthesis.cancel(); } catch { /* */ }
    if (S.audio) { S.audio.pause(); S.audio = null; }
    if (S.speaking) { S.speaking = false; setMic("idle"); }
  }
  // ---------------------------------------------------------------- numbers for the voice
  // An Indian voice reads "14" as "fourteen" and "10" as "ek shunya": every number is spoken as a word.
  const NUM_WORDS = {
    hi: { u: ("शून्य एक दो तीन चार पाँच छह सात आठ नौ दस ग्यारह बारह तेरह चौदह पंद्रह सोलह सत्रह अठारह उन्नीस " +
      "बीस इक्कीस बाईस तेईस चौबीस पच्चीस छब्बीस सत्ताईस अट्ठाईस उनतीस तीस इकतीस बत्तीस तैंतीस चौंतीस पैंतीस छत्तीस सैंतीस अड़तीस उनतालीस " +
      "चालीस इकतालीस बयालीस तैंतालीस चवालीस पैंतालीस छियालीस सैंतालीस अड़तालीस उनचास पचास इक्यावन बावन तिरपन चौवन पचपन छप्पन सत्तावन अट्ठावन उनसठ " +
      "साठ इकसठ बासठ तिरसठ चौंसठ पैंसठ छियासठ सड़सठ अड़सठ उनहत्तर सत्तर इकहत्तर बहत्तर तिहत्तर चौहत्तर पचहत्तर छिहत्तर सतहत्तर अठहत्तर उन्यासी " +
      "अस्सी इक्यासी बयासी तिरासी चौरासी पचासी छियासी सत्तासी अट्ठासी नवासी नब्बे इक्यानवे बानवे तिरानवे चौरानवे पंचानवे छियानवे सत्तानवे अट्ठानवे निन्यानवे").split(" "),
      hundred: (k, w) => `${w} सौ`, thousand: "हज़ार", lakh: "लाख", crore: "करोड़", point: "दशमलव",
      half: { 0.5: "आधा", 1.5: "डेढ़", 2.5: "ढाई" },
      unit: { g: "ग्राम", gm: "ग्राम", ml: "मिलीलीटर", kg: "किलो", l: "लीटर", L: "लीटर" } },
    mr: { u: ("शून्य एक दोन तीन चार पाच सहा सात आठ नऊ दहा अकरा बारा तेरा चौदा पंधरा सोळा सतरा अठरा एकोणीस " +
      "वीस एकवीस बावीस तेवीस चोवीस पंचवीस सव्वीस सत्तावीस अठ्ठावीस एकोणतीस तीस एकतीस बत्तीस तेहतीस चौतीस पस्तीस छत्तीस सदतीस अडतीस एकोणचाळीस " +
      "चाळीस एक्केचाळीस बेचाळीस त्रेचाळीस चव्वेचाळीस पंचेचाळीस सेहेचाळीस सत्तेचाळीस अठ्ठेचाळीस एकोणपन्नास पन्नास एक्कावन्न बावन्न त्रेपन्न चोपन्न पंचावन्न छप्पन्न सत्तावन्न अठ्ठावन्न एकोणसाठ " +
      "साठ एकसष्ठ बासष्ठ त्रेसष्ठ चौसष्ठ पासष्ठ सहासष्ठ सदुसष्ठ अडुसष्ठ एकोणसत्तर सत्तर एक्काहत्तर बाहत्तर त्र्याहत्तर चौऱ्याहत्तर पंच्याहत्तर शहात्तर सत्याहत्तर अठ्ठ्याहत्तर एकोणऐंशी " +
      "ऐंशी एक्क्याऐंशी ब्याऐंशी त्र्याऐंशी चौऱ्याऐंशी पंच्याऐंशी शहाऐंशी सत्याऐंशी अठ्ठ्याऐंशी एकोणनव्वद नव्वद एक्क्याण्णव ब्याण्णव त्र्याण्णव चौऱ्याण्णव पंचाण्णव शहाण्णव सत्त्याण्णव अठ्ठ्याण्णव नव्व्याण्णव").split(" "),
      hundred: (k, w, rest) => (k === 1 && !rest ? "शंभर" : `${w}शे`), thousand: "हजार", lakh: "लाख", crore: "कोटी", point: "दशांश",
      half: { 0.5: "अर्धा", 1.5: "दीड", 2.5: "अडीच" },
      unit: { g: "ग्रॅम", gm: "ग्रॅम", ml: "मिलि", kg: "किलो", l: "लिटर", L: "लिटर" } },
  };
  function numWords(n, W) {
    if (n < 100) return W.u[n];
    const parts = [];
    for (const [size, word] of [[1e7, W.crore], [1e5, W.lakh], [1e3, W.thousand]]) {
      if (n >= size) { parts.push(`${numWords(Math.floor(n / size), W)} ${word}`); n %= size; }
    }
    if (n >= 100) { const k = Math.floor(n / 100); n %= 100; parts.push(W.hundred(k, W.u[k], n)); }
    if (n) parts.push(W.u[n]);
    return parts.join(" ");
  }
  function sayNumbers(txt, lang) {
    const W = NUM_WORDS[lang];
    if (!W) return txt;
    return txt.replace(/(\d[\d,]*(?:\.\d+)?)(\s?(?:kg|gm|g|ml|l|L)\b)?/g, (m, num, unit) => {
      const plain = num.replace(/,/g, "");
      let words;
      if (!num.includes(",") && /^(91)?[6-9]\d{9}$/.test(plain)) words = plain.split("").map((d) => W.u[+d]).join(" ");   // phone numbers: digit by digit
      else {
        const v = parseFloat(plain);
        if (W.half[v]) words = W.half[v];
        else if (Number.isInteger(v)) words = numWords(v, W);
        else { const [a, b] = plain.split("."); words = `${numWords(+a, W)} ${W.point} ${b.length <= 2 && b[0] !== "0" ? numWords(+b, W) : b.split("").map((d) => W.u[+d]).join(" ")}`; }
      }
      return words + (unit ? " " + (W.unit[unit.trim()] || unit.trim()) : "");
    });
  }
  // emoji and marks are for the eye only: a voice would read 🙏 as "folded hands" and ✓ as "check mark"
  // and "UPI" in Latin letters comes out letter by letter in an Indian voice: give it the spoken word
  const UPI_SAY = { hi: "यूपीआई", mr: "यूपीआय", ta: "யூபிஐ", bn: "ইউপিআই", en: "U P I" };
  const forVoice = (txt, lang) => String(txt || "").replace(/\bupi\b/gi, UPI_SAY[lang] || UPI_SAY.hi).replace(/[\p{Extended_Pictographic}\u{1F3FB}-\u{1F3FF}\u200D\uFE0F\u2713\u2717\u2714\u2718]/gu, "")
    .replace(/\s+([।.,!?])/g, "$1").replace(/\s{2,}/g, " ").trim();
  // signs are for the eye: "+10 → 16" would come out as "jod das ... "
  const NUMBER_WORD = { hi: "नंबर", mr: "नंबर", ta: "எண்", bn: "নম্বর", en: "number" };
  // Item and customer names are stored in English letters ("Toor Dal (loose)", "Ramesh"). An Indian voice reads
  // those by English spelling rules ("tour dull"), so for the voice only they are written in its own script.
  const SAY_WORDS = (() => {
    const hi = {
      toor: "तूर", tur: "तूर", dal: "दाल", daal: "दाल", loose: "लूज़", chawal: "चावल", cheeni: "चीनी", chini: "चीनी",
      atta: "आटा", aata: "आटा", taaza: "ताज़ा", aashirvaad: "आशीर्वाद", annapurna: "अन्नपूर्णा", amul: "अमूल", maggi: "मैगी",
      noodles: "नूडल्स", "parle-g": "पारले जी", parle: "पारले", tata: "टाटा", salt: "सॉल्ट", fortune: "फ़ॉर्च्यून",
      sunflower: "सनफ़्लावर", oil: "ऑयल", surf: "सर्फ़", excel: "एक्सेल", lux: "लक्स", soap: "सोप", red: "रेड",
      label: "लेबल", tea: "टी", moong: "मूंग", chana: "चना", urad: "उड़द", masoor: "मसूर", besan: "बेसन", sooji: "सूजी",
      rava: "रवा", poha: "पोहा", ghee: "घी", doodh: "दूध", dahi: "दही", paneer: "पनीर", haldi: "हल्दी", mirchi: "मिर्ची",
      jeera: "जीरा", basmati: "बासमती", namak: "नमक", agarbatti: "अगरबत्ती", biscuit: "बिस्किट", bread: "ब्रेड",
      chai: "चाय", stall: "स्टॉल", tailor: "टेलर", mandir: "मंदिर", gali: "गली", kirana: "किराना", store: "स्टोर",
      apna: "अपना", ramesh: "रमेश", anup: "अनूप", lakshmi: "लक्ष्मी", anu: "अनु", seema: "सीमा", suresh: "सुरेश",
      raju: "राजू", sunita: "सुनीता", priya: "प्रिया",
    };
    const ta = {
      toor: "துவரம்", dal: "பருப்பு", loose: "லூஸ்", chawal: "சாவல்", cheeni: "சீனி", atta: "ஆட்டா", taaza: "தாசா",
      aashirvaad: "ஆசீர்வாத்", annapurna: "அன்னபூர்ணா", amul: "அமுல்", maggi: "மேகி", noodles: "நூடுல்ஸ்",
      "parle-g": "பார்லே ஜி", parle: "பார்லே", tata: "டாடா", salt: "சால்ட்", fortune: "ஃபார்ச்சூன்", sunflower: "சன்ஃப்ளவர்",
      oil: "ஆயில்", surf: "சர்ஃப்", excel: "எக்செல்", lux: "லக்ஸ்", soap: "சோப்", red: "ரெட்", label: "லேபிள்", tea: "டீ",
      chai: "சாய்", stall: "ஸ்டால்", tailor: "டெய்லர்", agarbatti: "அகர்பத்தி", ramesh: "ரமேஷ்", anup: "அனூப்",
      lakshmi: "லட்சுமி", anu: "அனு", apna: "அப்னா", kirana: "கிரானா", store: "ஸ்டோர்",
    };
    const bn = {
      toor: "তুর", dal: "ডাল", loose: "লুজ", chawal: "চাল", cheeni: "চিনি", atta: "আটা", taaza: "তাজা",
      aashirvaad: "আশীর্বাদ", annapurna: "অন্নপূর্ণা", amul: "আমুল", maggi: "ম্যাগি", noodles: "নুডলস", "parle-g": "পার্লে জি",
      parle: "পার্লে", tata: "টাটা", salt: "সল্ট", fortune: "ফরচুন", sunflower: "সানফ্লাওয়ার", oil: "অয়েল", surf: "সার্ফ",
      excel: "এক্সেল", lux: "লাক্স", soap: "সোপ", red: "রেড", label: "লেবেল", tea: "টি", chai: "চা", stall: "স্টল",
      tailor: "দর্জি", agarbatti: "আগরবাতি", ramesh: "রমেশ", anup: "অনুপ", lakshmi: "লক্ষ্মী", anu: "অনু", apna: "আপনা",
      kirana: "কিরানা", store: "স্টোর",
    };
    return { hi, mr: hi, ta, bn };
  })();
  // units after a number for the voices that sayNumbers() leaves alone
  const SAY_UNITS = { ta: { g: "கிராம்", gm: "கிராம்", kg: "கிலோ", ml: "மில்லி", l: "லிட்டர்" },
                      bn: { g: "গ্রাম", gm: "গ্রাম", kg: "কেজি", ml: "মিলি", l: "লিটার" } };
  function sayWords(txt, lang) {
    const W = SAY_WORDS[lang];
    if (!W) return txt;
    let out = txt.replace(/\(\s*(loose)\s*\)/gi, " $1").replace(/[A-Za-z][A-Za-z]*(?:-[A-Za-z]+)?/g, (w) => W[w.toLowerCase()] || w);
    const U = SAY_UNITS[lang];
    if (U) out = out.replace(/(\d)\s?(kg|gm|g|ml|l|L)\b/g, (m, d, u) => `${d} ${U[u.toLowerCase()]}`);
    return out.replace(/\s{2,}/g, " ");
  }
  // "Fortune Sunflower Oil 1 L" is read "one L": say the unit as a word
  const UNIT_WORDS = { en: { l: "litre", ml: "millilitre", g: "gram", kg: "kilo" },
    hi: { l: "लीटर", ml: "मिलीलीटर", g: "ग्राम", kg: "किलो" }, mr: { l: "लिटर", ml: "मिलिलिटर", g: "ग्रॅम", kg: "किलो" } };
  const sayUnits = (txt, lang) => {
    const w = UNIT_WORDS[lang] || UNIT_WORDS[lang === "en" ? "en" : "hi"] || UNIT_WORDS.en;
    return String(txt || "").replace(/(\d(?:[.,]\d+)?)\s*(kg|ml|l|g)\b(?!['’])/gi, (m, n, u) => `${n} ${w[u.toLowerCase()]}`);
  };
  const voiceText = (txt, lang) => sayNumbers(sayWords(sayUnits(forVoice(txt, lang), lang).replace(/\s*[→➜]\s*/g, ", ").replace(/(^|\s)\+(?=\d)/g, "$1")
    .replace(/\s*=\s*/g, ", ").replace(/#\s*(\d)/g, (m, d) => `${NUMBER_WORD[lang] || NUMBER_WORD.hi} ${d}`).replace(/#/g, ""), lang), lang);
  function speak(reply) {
    if (reply && reply.speak) reply = { ...reply, speak: voiceText(reply.speak, reply.lang) };
    if (!S.speakOn || !reply || !reply.speak) return Promise.resolve();
    S.speaking = true; setMic("speaking");
    const done = () => { if (S.speaking) { S.speaking = false; setMic("idle"); } };
    if (S.features.server_tts && (S.ttsFails || 0) < 2) {
      // Sarvam gets ~3 s to send the audio. After that, or on any error, the phone's own voice speaks: a slow
      // network never leaves the shopkeeper in silence with the mic shut (the server waits up to 30 s).
      // Two failures in a row: the phone's voice for the rest of this visit.
      const ctl = window.AbortController ? new AbortController() : null;
      const slow = setTimeout(() => ctl && ctl.abort(), 3000);
      const fallback = () => {
        clearTimeout(slow); S.ttsFails = (S.ttsFails || 0) + 1; dbg("sarvam voice: fallback");
        return S.speaking ? browserSpeak(reply).then(done) : done();
      };
      return fetch("/api/tts", { method: "POST", headers: { "Content-Type": "application/json" }, signal: ctl ? ctl.signal : undefined,
        body: JSON.stringify({ text: reply.speak, lang: reply.lang }) })
        .then((r) => { if (!r.ok) throw new Error("tts"); return r.blob(); })
        .then((blob) => new Promise((resolve, reject) => {
          clearTimeout(slow);
          if (!S.speaking) { resolve(); return; }          // the mic was tapped while Sarvam was busy
          const a = new Audio(URL.createObjectURL(blob)); S.audio = a;
          a.onended = () => { S.ttsFails = 0; done(); resolve(); };
          a.onpause = () => { if (!S.speaking) resolve(); };   // stopSpeaking() (a tap on the mic) ends it here
          a.onerror = () => reject(new Error("audio"));
          a.play().catch(reject);
        }))
        .catch(fallback);
    }
    return browserSpeak(reply).then(done);
  }
  // Chrome stops a single utterance after ~15 s, so a long reply (the closing summary) is spoken sentence by
  // sentence. stopSpeaking() ends the whole chain.
  function speechChunks(text) {
    const parts = String(text).match(/[^।.!?]+[।.!?]*\s*/g) || [String(text)];
    const out = [];
    for (const p of parts) {
      const last = out[out.length - 1];
      if (last && (last + p).length <= 160) out[out.length - 1] = last + p; else out.push(p);
    }
    return out.map((x) => x.trim()).filter(Boolean);
  }
  function browserSpeak(reply) {
    if (!window.speechSynthesis) return Promise.resolve();
    const bcp = LANG_BCP[reply.lang] || "hi-IN";
    const v = findVoice(bcp);
    if (!v && S.voices.length) {
      // no voice for this language on this device: stay silent rather than read it in another language
      warnNoVoice(reply.lang);
      return Promise.resolve();
    }
    const gen = (S.speechGen = (S.speechGen || 0) + 1);
    const one = (text) => new Promise((resolve) => {
      if (gen !== S.speechGen) return resolve();
      const u = new SpeechSynthesisUtterance(text);
      u.lang = bcp; u.rate = 1.0;
      if (v) u.voice = v;
      let finished = false, poll = 0;
      const fin = () => { if (!finished) { finished = true; clearInterval(poll); resolve(); } };
      u.onend = fin; u.onerror = fin;
      // Chrome sometimes never fires onend: then the mic stayed shut for up to ~20 s after a long reply and a
      // "हाँ" said meanwhile was lost. speechSynthesis.speaking does go false: watch it too.
      const t0 = Date.now();
      poll = setInterval(() => { if (Date.now() - t0 > 700 && !speechSynthesis.speaking && !speechSynthesis.pending) fin(); }, 200);
      setTimeout(fin, 2500 + text.length * 110);
      speechSynthesis.speak(u);
    });
    return speechChunks(reply.speak).reduce((chain, part) => chain.then(() => (gen === S.speechGen ? one(part) : null)),
      Promise.resolve());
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
    addMsg("sys", "🔇 " + t("no_voice", { lang: L ? L.native : lang }));
  }
  if (window.speechSynthesis) speechSynthesis.addEventListener?.("voiceschanged", loadVoices);

  // ---------------------------------------------------------------- language
  function applyI18n() {
    document.documentElement.lang = uiLang();
    document.title = t("app_name") === "Khata Vaani" ? "Khata Vaani" : `${t("app_name")} · Khata Vaani`;
    $$("[data-i18n]").forEach((el) => { el.textContent = t(el.dataset.i18n); });
    // nav labels carry their own icon, so drop the emoji at the start of the text
    $$(".nav-lbl").forEach((el) => { el.textContent = el.textContent.replace(/^[^\p{L}\p{N}]+/u, ""); });
    $$("[data-i18n-ph]").forEach((el) => { el.placeholder = t(el.dataset.i18nPh); });
    const L = LANGS.find((x) => x.code === S.lang);
    $("#langBtnText").textContent = L ? L.native : "Language";
    setMic(S.listening ? "listening" : "idle");
    renderEngine();
    renderVoiceChip();
    // what is already on screen is drawn again in the new language at once, without waiting for the server
    if (S.sum) renderSummary();
    if (S.rems) renderReminders(S.rems);
    renderOffline();
    latinTree(document.body);
    if (S.sum && S.customers) renderCustomers(S.customers);
    if (document.body.dataset.tab) {
      const nav = document.body.dataset.tab === "remind" ? "khata" : document.body.dataset.tab;
      const lbl = document.querySelector(`.tab-btn[data-tab="${nav}"] .nav-lbl`);
      $("#topTitle").textContent = document.body.dataset.tab === "remind" ? t("h_remind") : lbl ? lbl.textContent : "";
    }
  }
  function openLangPicker(firstRun) {
    $("#langGrid").innerHTML = LANGS.map((L) => `<button class="lang-card ${L.code === S.lang ? "selected" : ""}"
        data-code="${L.code}" ${L.ready ? "" : "disabled"} lang="${L.code}">
        <span class="native">${esc(L.native)}</span><small class="eng">${esc(L.english)}</small>
        ${L.ready ? `<span class="sample">${esc(L.sample || L.example)}</span>` : ""}
        ${L.beta ? `<span class="tag">beta</span>` : ""}
        ${L.ready ? "" : `<span class="tag">coming soon</span>`}</button>`).join("");
    // each card speaks for itself; the note is in the shop's current language (Hindi + English on first run)
    // first visit: plain English, like the login page; each language button shows its own name
    $("#langSheet .lang-sub").textContent = S.lang ? t("lang_sub") : I18N.en.lang_sub;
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
    const firstPick = !store.get("bk_lang", null);   // the very first language choice on this phone
    S.lang = code;
    store.set("bk_lang", code);
    if (changed && !(S.shop && S.shop.is_demo)) api("/api/me", { method: "PATCH", body: JSON.stringify({ lang: code }) }).catch(() => {});
    $("#langSheet").close();
    if ($("#settingsSheet").open) $("#settingsSheet").close();
    // stop hands-free too: otherwise its loop opens the mic again by itself, and the next tap (meant to start)
    // stops it, so the first sentence in the new language was lost. Half-heard words are dropped as well.
    pauseLoop(); stopListening(); stopSpeaking();
    S.heard = ""; S.awake = 0;
    if (changed) {
      // a question left open in the old language ("Ramesh को WhatsApp पर रसीद भेजें?") would stay on the English
      // screen: the new language starts a fresh talk, with no half-done entry carried over
      S.sid = rid(); store.set("bk_sid", S.sid);
      renderCard(null);
    }
    applyI18n();
    refreshAll();
    if (!changed && $("#chat").children.length) return;
    // a new language starts a clean chat: old greetings in other languages don't pile up
    if (changed) $("#chat").innerHTML = "";
    addMsg("sys", t("lang_set"), { greet: true });
    try {
      const w = await api(`/api/welcome?lang=${code}`);
      addMsg("bot", w.text, { reply: w, greet: true });
      loadVoices();
      // the first language pick is the first tap: the intro chime plays once, then the welcome is spoken
      const wait = (firstPick && window.kvChime) ? window.kvChime() : 0;
      setTimeout(() => speak(w), wait);   // this click is a user gesture, so the browser allows speech now
    } catch { /* */ }
  }
  $("#langBtn").addEventListener("click", () => openLangPicker(false));
  $("#settingsLang").addEventListener("click", () => openLangPicker(false));

  // ---------------------------------------------------------------- speech in
  function speechLang() {
    if (VOICE_CHOICE.includes(S.lang)) return voiceEnglish() ? "en-IN" : "hi-IN";
    return LANG_BCP[S.lang] || "hi-IN";
  }
  // Telugu / Kannada screens (beta) have no recogniser of their own: Chrome's Hindi one takes Hinglish but hears
  // English badly ("took 50" -> "250", a lone "yes" -> nothing); the English one is the reverse. The shopkeeper
  // picks with the chip under the mic; remembered per language.
  const VOICE_CHOICE = ["te", "kn"];
  const voiceEnglish = () => { try { return localStorage.getItem("bk_voice_" + S.lang) === "en"; } catch { return false; } };
  function renderVoiceChip() {
    const b = document.getElementById("voiceChip");
    if (!b) return;
    b.hidden = !VOICE_CHOICE.includes(S.lang);
    if (b.hidden) return;
    const en = voiceEnglish();
    b.innerHTML = `🎙 <span class="${en ? "" : "on"}">हिंदी / Hinglish</span> · <span class="${en ? "on" : ""}">English</span>`;
    b.setAttribute("aria-pressed", en ? "true" : "false");
  }
  document.getElementById("voiceChip")?.addEventListener("click", () => {
    const en = !voiceEnglish();
    try { localStorage.setItem("bk_voice_" + S.lang, en ? "en" : "hi"); } catch {}
    renderVoiceChip(); renderEngine();
    toast("🎙 " + (en ? "English" : "हिंदी / Hinglish"));
    if (S.listening) {                     // listen again at once with the other recogniser
      const loop = S.loop; stopListening();
      if (loop) setTimeout(() => { if (S.loop && !S.listening && !S.busy) startListening(); }, 350);
    }
  });
  function setMic(mode) {
    const m = $("#mic");
    m.classList.remove("listening", "busy", "speaking");
    if (mode !== "idle") m.classList.add(mode);
    m.classList.toggle("looping", !!S.loop);
    $("#micHint").textContent = (S.loop && mode === "listening") ? (wakeOn() && !(S.awake > 0) ? t("wake_wait") : t("loop_on")) : ({
      idle: t("mic_idle"), listening: t("mic_listening"), busy: t("mic_busy"), speaking: t("mic_speaking"),
    }[mode] || "");
  }
  // Sarvam listens when the server makes it the mic for everyone (SARVAM_STT=on), or when this phone turned on
  // "Sarvam mic" in Settings; otherwise the browser mic, which is what was tested for the demo
  const sarvamMic = () => !!(S.features.server_stt || (S.features.stt_available && store.get("kv_sarvam_mic", false)));
  function startListening() {
    if (S.listening || S.busy) return;
    if (navigator.onLine === false) { toast(t("off_voice")); $("#typeIn").focus(); return; }
    S.listenAt = Date.now();
    stopSpeaking();
    if (sarvamMic() && window.MediaRecorder && navigator.mediaDevices) return recordForServer();
    if (SR) return browserListen();
    toast(t("no_sr"));
  }
  function stopListening() {
    if (S.rec) { S.rec._stopped = true; try { S.rec.stop(); } catch { /* */ } }
    if (S.media && S.media.state === "recording") { S.media._stopped = true; S.media.stop(); }
  }
  // after a pause, how long to wait for the rest of the sentence (only while a sentence is being heard)
  const graceMs = () => (S.grace ? 0 : 1);
  // A sentence that already ends like a finished command ("याद दिलाओ", "...उधार", "हाँ") is sent at once,
  // without the extra listen that waits for the rest of it. "galle mein" or "Ramesh ko 200" still wait.
  const DONE_END = /(?:^|\s)(दिलाओ|दिलाइए|दिलाना|दे दो|दीजिए|दिए|दिया|दिये|लिए|लिया|है|हैं|था|थे|करो|कीजिए|कर दो|लिखो|लिखिए|बताओ|बताइए|दिखाओ|भेजो|उधार|उधारी|जमा|बंद|रद्द|हटाओ|हाँ|हां|नहीं|ठीक|गया|गई|आहे|द्या|करा|सांगा|दाखवा|দাও|দিন|আছে|করো|বলো|দেখাও|ধার|জমা|dilao|dilaiye|de do|diye|diya|liye|liya|hai|hain|karo|likho|batao|dikhao|bhejo|udhaar|udhar|udhari|jama|band|cancel|haan|han|nahi|nahin|theek|thik|ok|okay|बाद|तक|देगा|देगी|देंगे|दूँगा|दूंगा|लेगा|लेगी|महीने|महीना|साल|हफ्ते|हफ़्ते|दिन|नंतर|पर्यंत|देईल|देतील|महिन्यांनी|दिवसांनी|পরে|নাগাদ|দেবে|দেবেন|দিল|দিলাম|দিয়েছে|নিল|নিয়েছে|বাকি|কিনেছে|கழித்து|வரை|தருவார்|தருவேன்|கடன்|கொடுத்தார்|கொடுத்தேன்|வாங்கினார்|வாங்கினேன்|சரி|ஆமா|இல்லை|दिले|घेतले|घेतला|दिला|बाकी|हवे|पाहिजे|kadan|koduthar|vanginar|dile|ghetle|baad|tak|dega|degi|denge|later|credit|paid|given|taken|months?|days?|weeks?|years?|yes|no|done|cancel)[\s।.!?]*$/iu;
  const soundsDone = (txt) => DONE_END.test(txt) || isAnswer(txt);
  // a command (has a number or 3+ words), not a lone "हाँ" / "नहीं" / "बंद": only commands get the extra tail
  // (a short "Ramesh paid 50" counts as a command: the "short amount is an answer" rule is for when the app asked)
  const isCommand = (txt) => !ANSWER_RE.test(txt) && (/\p{Nd}/u.test(txt) || txt.trim().split(/\s+/).length >= 3);
  // the app asked something ("सही है?", "कब तक देंगे?"): what comes back is the whole answer
  // (an offer - "send a receipt?" - is not: the next customer's sentence may come instead, with a pause in it,
  // and its short answers "haan" / "nahi" are caught as finished anyway)
  const qOpen = () => !!S.qState && S.qState !== "idle" && !/^offer_/.test(S.qState);
  // how long a finished-sounding sentence may stand still before we stop listening ourselves, instead of
  // waiting for the phone to notice the silence (it often waits 1-2 s, and sometimes never ends at all)
  const settleMs = () => (qOpen() ? 550 : 1300);
  // a sentence that stops on "और / aur / and / फिर / बाकी" has more coming: never cut it there
  const MORE_END = /(?:^|\s)(और|फिर|बाकी|तथा|एवं|आणि|मग|आর|এবং|তারপর|বাকি|மற்றும்|அப்புறம்|aur|or|phir|fir|and|then|plus|baaki|baki|ani|mag|ar|appuram)[\s,।.]*$/iu;
  const wantsMore = (txt) => MORE_END.test(txt);
  // after a finished-sounding command, listen ~1 s more: "रमेश ने 50 दिए … और 100 लिए" is one sentence
  const TAIL_MS = 1000;
  function browserListen(grace) {
    const rec = new SR();
    S.grace = !!grace;
    if (grace) {   // the follow-up listen: give up quietly if nothing more comes (1-2 s, see S.graceWait)
      setTimeout(() => { if (S.rec === rec && !rec._got) try { rec.stop(); } catch { /* */ } }, S.graceWait || 1100);
    }
    S.rec = rec; S.listening = true; setMic("listening");
    rec.lang = speechLang(); rec.interimResults = true; rec.maxAlternatives = 1; rec.continuous = false;
    let finalText = "", lastInterim = "", errored = false;
    dbg("start " + rec.lang + (grace ? " (rest)" : ""));
    rec.onaudiostart = () => dbg("mic on");
    rec.onspeechstart = () => dbg("speech");
    rec.onresult = (ev) => {
      let interim = "";
      for (let i = ev.resultIndex; i < ev.results.length; i++) {
        const r = ev.results[i];
        if (r.isFinal) finalText += r[0].transcript; else interim += r[0].transcript;
      }
      if (interim.trim()) lastInterim = interim.trim();
      if ((finalText + interim).trim()) rec._got = true;
      // a sentence that already sounds finished ("हाँ सही है", "…500 देगा", "3.5 महीने बाद") and then stands
      // still is sent at once: the reply comes ~1 s sooner, and a "हाँ" the phone never closes is not lost
      clearTimeout(rec._settle);
      const sofar = ((S.heard ? S.heard + " " : "") + finalText + " " + interim).trim();
      if (sofar && !wantsMore(sofar) && (soundsDone(sofar) || (qOpen() && isAnswer(sofar)))) {
        rec._settle = setTimeout(() => {
          if (S.rec === rec) { dbg("settled: " + sofar.slice(0, 40)); rec._early = true; try { rec.stop(); } catch { /* */ } }
        }, settleMs());
      }
      dbg((finalText ? "final: " + finalText : "heard: " + interim).slice(0, 60));
      $("#live").textContent = ((S.heard ? S.heard + " " : "") + finalText + " " + interim).trim();
    };
    rec.onerror = (ev) => {
      dbg("error: " + ev.error);
      if (ev.error === "not-allowed" || ev.error === "service-not-allowed") { errored = true; toast(t("mic_perm")); }
      else if (ev.error === "network") { errored = true; toast(navigator.onLine === false ? t("off_voice") : t("sr_network")); }
      else if (ev.error === "language-not-supported") { errored = true; toast(t("sr_lang")); }
      else if (ev.error === "audio-capture") { errored = true; toast(t("mic_taken")); }   // another app has the mic
    };
    rec.onend = () => {
      clearTimeout(rec._settle);
      S.listening = false; S.rec = null; setMic("idle"); $("#live").textContent = "";
      dbg("end" + (finalText ? "" : lastInterim ? " (no final, using: " + lastInterim + ")" : ""));
      if (errored) { S.heard = ""; pauseLoop(); return; }
      // laptop Chrome often ends a turn without a "final" result: what it showed in grey is what was said
      // ("Catawani" stood on the screen and was then thrown away). A stop by the shopkeeper still drops it.
      const said = (finalText || (rec._stopped ? "" : lastInterim)).trim();
      // a phone stops at the first small pause: keep what was heard and listen once more briefly,
      // so "galle mein ... 2000 hai" arrives as one sentence, not as "galle" and then "2000"
      const sofarAll = ((S.heard || "") + " " + said).trim();
      // listen on for the rest when: the sentence is unfinished, it ends on "और / and / बाकी" (2 s), or the
      // phone itself closed a finished-sounding command after a short pause (1 s: "…50 दिए … और 100 लिए").
      // Not when the app asked a question ("सही है?") or after we already waited out a 1.3 s silence ourselves.
      const more = wantsMore(sofarAll);
      if (said && graceMs() && !qOpen() && (more || (!rec._early && (!soundsDone(sofarAll) || isCommand(sofarAll))))) {
        S.graceWait = more ? 2000 : soundsDone(sofarAll) ? TAIL_MS : 1100;
        S.heard = (S.heard ? S.heard + " " : "") + said;
        // not straight from onend: laptop Chrome refuses a new start inside the old one's end, and the words
        // already heard were then lost (the mic went red right after "Catawani")
        return setTimeout(() => browserListen(true), 120);
      }
      const all = ((S.heard || "") + " " + said).trim();
      S.heard = "";
      if (!all && S.loop) return quietTurn();       // nothing said: listen again quietly
      if (!all && rec._stopped) return setMic("idle"); // the shopkeeper stopped it: no "आवाज़ साफ़ नहीं आई"
      deliver(all);
    };
    try { rec.start(); S.startFails = 0; } catch (e) {
      dbg("start failed: " + (e && e.name));
      S.listening = false; S.rec = null; setMic("idle");
      // never lose what was already heard; otherwise try again shortly (a few times) in hands-free
      if (S.heard) { const all = S.heard; S.heard = ""; return deliver(all); }
      S.startFails = (S.startFails || 0) + 1;
      if (S.loop && S.startFails <= 3) setTimeout(() => { if (S.loop && !S.busy && !S.listening) startListening(); }, 500);
    }
  }
  // ?debug=1 (remembered): a small strip with what the browser's speech engine reports, to see why words are missed
  const DEBUG = (() => { try { const q = new URLSearchParams(location.search).get("debug");
    if (q !== null) localStorage.setItem("bk_debug", q === "0" ? "" : "1"); return !!localStorage.getItem("bk_debug"); } catch { return false; } })();
  function dbg(msg) {
    if (!DEBUG) return;
    let el = document.getElementById("sttDebug");
    if (!el) {
      el = document.createElement("pre"); el.id = "sttDebug";
      el.style.cssText = "position:fixed;left:4px;bottom:150px;z-index:9999;max-width:70vw;margin:0;padding:4px 6px;" +
        "font:11px/1.3 monospace;background:rgba(0,0,0,.72);color:#9f9;border-radius:6px;pointer-events:none;white-space:pre-wrap";
      document.body.appendChild(el);
    }
    const st = `loop=${S.loop ? 1 : 0} awake=${S.awake || 0} sess=${Date.now() < (S.sessionUntil || 0) ? 1 : 0} q=${S.qState || "-"}`;
    S.dbgLines = [...(S.dbgLines || []).slice(-7), new Date().toTimeString().slice(3, 8) + " " + msg];
    el.textContent = S.dbgLines.join("\n") + "\n" + st;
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
      if (!spoke) { setMic("idle"); return S.loop ? quietTurn() : media._stopped ? null : send("", { noAuto: true }); }
      setMic("busy");
      const blob = new Blob(chunks, { type: media.mimeType || "audio/webm" });
      const fd = new FormData();
      fd.append("audio", blob, "speech." + (blob.type.includes("mp4") ? "m4a" : blob.type.includes("ogg") ? "ogg" : "webm"));
      fd.append("lang", S.lang || "");
      try {
        // Sarvam gets ~8 s; after that (or on any error) this visit goes back to the browser mic
        const ctl = window.AbortController ? new AbortController() : null;
        const slow = setTimeout(() => ctl && ctl.abort(), 8000);
        let r;
        try { r = await api("/api/stt", { method: "POST", body: fd, signal: ctl ? ctl.signal : undefined }); }
        finally { clearTimeout(slow); }
        setMic("idle");
        if (!r.transcript && S.loop) return quietTurn();
        deliver(r.transcript || "");
      } catch (e) {
        setMic("idle");
        dbg("sarvam mic failed: " + String((e && e.data && (e.data.detail || e.data.error)) || (e && e.message) || e).slice(0, 160));
        toast(t("stt_fallback"));
        S.features.server_stt = false; S.features.stt_available = false; renderEngine();   // back to the browser mic
        if (SR) browserListen();
      }
    };
    media.start();
    requestAnimationFrame(tick);
  }

  // ---------------------------------------------------------------- data views
  async function refreshAll(flashIt) {
    try {
      // one slow or failed call (a sleeping server) must not leave every screen old: each part is drawn on its own
      const got = await Promise.allSettled([api("/api/summary"), api("/api/customers"),
        api("/api/reminders"), api("/api/entries?limit=80"), api("/api/products"), api("/api/bills?today=true"),
        api("/api/questions")]);
      const [sum, custs, rems, ents, prods, bills, qs] = got.map((g) => (g.status === "fulfilled" ? g.value : null));
      if (!sum) throw (got[0].reason || new Error("summary"));
      if (qs) renderQuestions(qs);
      api("/api/galla").then(renderGalla).catch(() => {});
      loadBuy();
      loadSuppliers();
      api("/api/closings?limit=14").then((r) => renderClosings(r.closings)).catch(() => {});
      S.sum = sum;
      renderSummary();
      if (flashIt) flash(".summary");
      S.sales = sum.sales;
      if (prods) S.products = prods;
      if (custs) { S.customers = custs; renderCustomers(custs); }
      if (rems) { S.rems = rems; renderReminders(rems); }
      if (ents) renderEntries(ents);
      if (prods) renderProducts();
      if (bills) renderBills(bills);
      renderSales(sum.sales);
    } catch (e) { toast(t("load_err") + " " + e.message); }
  }
  function renderSummary() {
    const sum = S.sum;
    store.set("kv_last_sum", sum);              // the last numbers, shown while there is no internet
    $("#totalDue").textContent = inr(sum.total_outstanding);
    $("#owingCount").textContent = `${sum.customers_owing} ${sum.customers_owing === 1 && uiLang() === "en" ? "customer" : t("customers_n")}`;
    $("#todayGiven").textContent = inr(sum.today_given);
    $("#todayRecv").textContent = inr(sum.today_received);
    $("#todaySales").textContent = inr(sum.sales ? sum.sales.total : sum.today_sales);
  }
  function flash(sel) { const el = $(sel); if (!el) return; el.classList.remove("flash"); void el.offsetWidth; el.classList.add("flash"); }
  function markHTML(m) {
    if (!m) return "";
    const cls = m === "wrong" ? "mark-wrong" : "mark-ok";
    return `<div class="mark ${cls}">${t(m === "ok" ? "mark_ok" : m === "wrong" ? "mark_wrong" : "mark_resolved")}</div>`;
  }
  function dayCardHTML(d) {
    const row = (k, v, cls) => `<div class="dc-row"><span>${esc(k)}</span><b class="${cls || ""}">${v}</b></div>`;
    const T = d.totals || {};
    const g = d.galla || {};
    const split = (a, b) => `<small class="muted">${t("cash")} ${inr(a)} · UPI ${inr(b)}</small>`;
    return `<header><span class="who">🌙 ${t("day_title")}</span><span class="pill">${esc(new Date(d.date).toLocaleDateString("en-IN"))}</span></header>
      <div class="body day-card">
        <div class="dc-sec">💰 ${t("sec_money")}</div>
        <div class="dc-big"><span>${t("dc_sales")}</span><b>${inr(T.sales || 0)}</b></div>
        <div class="dc-grid">
          <div><small>${t("cash")}</small><b>${inr(T.cash || 0)}</b></div>
          <div><small>UPI</small><b>${inr(T.upi || 0)}</b></div>
          <div><small>${t("udhaar")}</small><b class="red">${inr(T.udhaar || 0)}</b></div>
        </div>
        ${row(t("dc_collected"), `${inr(T.collected || 0)} ${T.collected ? split(T.collected_cash, T.collected_upi) : ""}`, "green")}
        ${row(t("g_exp_total"), inr(T.expenses || 0), T.expenses ? "red" : "")}
        ${g.expected != null ? row(t("g_expected"), inr(g.expected)) : ""}
        ${g.diff != null ? `<div class="mark ${Math.abs(g.diff) < 0.01 ? "mark-ok" : "mark-wrong"}">${Math.abs(g.diff) < 0.01 ? t("g_match") : g.diff < 0 ? t("g_short", { d: inr(-g.diff) }) : t("g_extra", { d: inr(g.diff) })}</div>` : ""}
        ${stockHTML(d.stock)}
        ${supCloseHTML(d.suppliers)}
        <div class="dc-sec">👥 ${t("sec_udhaar")}</div>
        ${row(t("total_due"), `${inr(T.outstanding || 0)} <small class="muted">${t("dc_owing_n", { n: T.customers_owing || 0 })}</small>`)}
        ${d.overdue.length ? `<div class="dc-sub">${t("owing_longest")}</div>` + d.overdue.map((o) => `<div class="dc-row"><span>${esc(o.label)} <small class="muted">${t("days_n", { n: o.days })}</small></span><b class="red">${inr(o.balance)}</b></div>`).join("") : ""}
        ${d.questions ? `<div class="mark mark-wrong">❓ ${t("questions")}: ${d.questions}</div>` : ""}
      </div>`;
  }
  // suppliers on the closing card: paid today, goods on a bill today, what is owed, what falls due
  function supCloseHTML(sp) {
    if (!sp || !(sp.paid_today || sp.goods_today || sp.owe_total)) return "";
    const r = (k, v, cls) => `<div class="dc-row"><span>${k}</span><b class="${cls || ""}">${v}</b></div>`;
    return `<div class="dc-sec">🚚 ${t("h_sup")}</div>
      ${sp.paid_today ? r(t("sup_paid"), inr(sp.paid_today), "green") : ""}
      ${sp.goods_today ? r(t("sup_goods"), inr(sp.goods_today)) : ""}
      ${r(t("sup_total_h"), inr(sp.owe_total), sp.owe_total ? "red" : "")}
      ${(sp.due || []).map((x) => `<div class="dc-row"><span>${esc(x.name)} <small class="muted">${esc(x.overdue ? "⚠ " + t("sup_overdue") : t("sup_due_on", { d: fmtDate(x.due_date) }))}</small></span><b class="red">${inr(x.amount)}</b></div>`).join("")}`;
  }
  // today's stock as a plain table: morning | came in | sold | left, sold items first
  function stockHTML(st) {
    if (!st) return "";
    const n = (v) => (v == null ? "?" : (Math.abs(v) < 1e-9 ? "–" : String(+(+v).toFixed(3))));
    const hasAdj = st.rows.some((r) => Math.abs(r.adjust) > 1e-9);
    const tr = (r) => `<tr class="st-${r.status}"><td>${esc(r.label)}<small>${esc(UNIT_T(r.unit))}</small></td>
      <td>${n(r.opening)}</td><td>${n(r.in)}</td>${hasAdj ? `<td>${n(r.adjust)}</td>` : ""}<td class="st-sold">${n(r.sold)}</td>
      <td class="st-left">${r.closing == null ? "?" : String(+(+r.closing).toFixed(3))}${r.status === "out" ? " ⛔" : r.status === "low" ? " ⚠️" : ""}</td></tr>`;
    const head = `<tr><th>${t("st_item")}</th><th>${t("st_open")}</th><th>${t("st_in")}</th>${hasAdj ? `<th>${t("st_adj")}</th>` : ""}<th>${t("st_sold")}</th><th>${t("st_left")}</th></tr>`;
    const active = st.rows.filter((r) => r.sold > 0 || Math.abs(r.in) > 1e-9 || Math.abs(r.adjust) > 1e-9);
    const out = st.out.length ? `<div class="st-line st-out">⛔ ${t("st_out")}: ${st.out.map(esc).join(", ")}</div>` : "";
    const low = st.low.length ? `<div class="st-line st-low">⚠️ ${t("st_low")}: ${st.low.map(esc).join(", ")}</div>` : "";
    const unl = st.unlinked.count ? `<div class="sub muted">ℹ️ ${t("st_unlinked", { n: st.unlinked.count })}</div>` : "";
    return `<div class="dc-sec">📦 ${t("sec_stock")}</div>
      ${active.length ? `<div class="st-wrap"><table class="st-table">${head}${active.map(tr).join("")}</table></div>` : `<div class="sub">${t("st_none_sold")}</div>`}
      ${unl}${active.some((r) => r.closing == null || r.opening == null) ? `<div class="sub muted">? = ${t("st_not_counted")}</div>` : ""}
      ${out}${low}`;
  }
  // "aaj ki saari entry": every row with date-time, type, who, items, method, note; filters by type and method
  const TX_KINDS = { sale: ["bill", "sale"], udhaar: ["credit_given"], paid: ["credit_received"], expense: ["expense"], stock: ["stock_in", "stock_adjust"] };
  const txKind = (x) => (x.kind === "bill" ? t("tx_bill") : x.kind === "expense" ? t("tx_expense")
    : x.kind === "stock_in" ? t("tx_stock_in") : x.kind === "stock_adjust" ? t("tx_stock_adjust") : typeLabel(x.kind));
  const txMethod = (m) => ({ cash: t("cash"), upi: "UPI", udhaar: t("udhaar"), part: t("tx_part") }[m] || "");
  function txRowHTML(x) {
    const items = (x.items || []).map((i) => esc(i.name) + (i.qty ? ` ${qtyTxt(i.qty, i.unit)}` : "") + (i.amount != null && x.kind === "bill" ? ` ${inr(i.amount)}` : "")).join(", ");
    const who = x.who ? (x.kind === "expense" ? catLabel(x.who) : x.who) : "";
    const cls = x.kind === "credit_received" ? "green" : (x.kind === "credit_given" || x.kind === "expense") ? "red" : "";
    const day = new Date(x.at).toLocaleDateString("en-IN", { day: "numeric", month: "short" });
    if (x.reason && x.reason !== "count") x = { ...x, note: t("dmg_" + x.reason) };
    const method = x.kind === "bill" && x.method === "part" ? `${txMethod(x.paid_method)} ${inr(x.paid)} + ${t("udhaar")} ${inr(x.due)}` : txMethod(x.method);
    return `<div class="tx-row${x.cancelled ? " tx-x" : ""}" data-kind="${esc(x.kind)}" data-method="${esc(x.kind === "bill" && x.method === "part" ? "part" : x.method || "")}">
      <div class="tx-top"><span><small class="muted">${day} ${esc(x.time)}</small> <b>${esc(txKind(x))}</b>${who ? " · " + esc(who) : ""}</span>
      <b class="${cls}">${x.amount != null ? inr(x.amount) : "—"}</b></div>
      ${items ? `<div class="sub">${items}</div>` : ""}
      <div class="tx-meta">${method ? `<span class="chip-s">${esc(method)}</span>` : ""}${x.note ? `<span class="muted">${esc(x.note)}</span>` : ""}${x.cancelled ? `<span class="chip-s red">${t("tx_cancelled")}</span>` : ""}</div></div>`;
  }
  function txListHTML(tx) {
    const kinds = ["all", ...Object.keys(TX_KINDS)].map((k) => `<button type="button" class="chip${k === "all" ? " on" : ""}" data-fk="${k}">${t("txf_" + k)}</button>`).join("");
    const methods = ["all", "cash", "upi", "udhaar"].map((m) => `<button type="button" class="chip${m === "all" ? " on" : ""}" data-fm="${m}">${m === "all" ? t("txf_all_pay") : txMethod(m)}</button>`).join("");
    return `<details class="tx-list"><summary>${t("tx_all", { n: tx.filter((x) => !x.cancelled).length })}</summary>
      <div class="tx-filters">${kinds}</div><div class="tx-filters">${methods}</div>
      <div class="tx-rows">${tx.map(txRowHTML).join("")}</div><div class="sub tx-none" hidden>${t("tx_none")}</div></details>`;
  }
  function bindTxFilters(root) {
    const box = root.querySelector(".tx-list");
    if (!box) return;
    let fk = "all", fm = "all";
    const apply = () => {
      let shown = 0;
      box.querySelectorAll(".tx-row").forEach((r) => {
        const okK = fk === "all" || TX_KINDS[fk].includes(r.dataset.kind);
        const m = r.dataset.method;
        const okM = fm === "all" || m === fm || (m === "part" && (fm === "udhaar" || fm === "cash" || fm === "upi"));
        r.hidden = !(okK && okM); if (!r.hidden) shown++;
      });
      box.querySelector(".tx-none").hidden = shown > 0;
    };
    box.querySelectorAll("[data-fk]").forEach((b) => b.addEventListener("click", () => {
      fk = b.dataset.fk; box.querySelectorAll("[data-fk]").forEach((x) => x.classList.toggle("on", x === b)); apply(); }));
    box.querySelectorAll("[data-fm]").forEach((b) => b.addEventListener("click", () => {
      fm = b.dataset.fm; box.querySelectorAll("[data-fm]").forEach((x) => x.classList.toggle("on", x === b)); apply(); }));
  }
  function renderClosings(list) {
    const box = $("#closingsBox");
    if (!box) return;
    if (!list.length) { box.innerHTML = ""; return; }
    box.innerHTML = `<details class="receipt closings"><summary class="dc-sub">${t("closings_h")}</summary><div class="body">` + list.map((c) => {
      const f = c.figures || {};
      return `<div class="tx-row"><div class="tx-top"><span><b>${esc(new Date(c.day).toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short" }))}</b>
        <small class="muted">${t("closed_at", { t: esc(c.at.slice(11, 16)) })}</small></span><b>${inr(f.sales || 0)}</b></div>
        <div class="sub">${t("cash")} ${inr(f.cash || 0)} · UPI ${inr(f.upi || 0)} · ${t("udhaar")} ${inr(f.udhaar || 0)} · ${t("dc_collected")} ${inr(f.collected || 0)} · ${t("g_exp_total")} ${inr(f.expenses || 0)}</div></div>`;
    }).join("") + "</div></details>";
  }
  function renderGalla(g) {
    const row = (k, v, cls) => `<div class="dc-row"><span>${esc(k)}</span><b class="${cls || ""}">${v}</b></div>`;
    let body = "";
    if (g.opening == null) {
      body = `<div class="sub">${t("g_no_open")}</div>`;
    } else {
      body = row(t("g_open"), inr(g.opening)) + row("+ " + t("g_sales"), inr(g.cash_sales), "green")
        + row("+ " + t("g_recv"), inr(g.cash_received), "green") + row("− " + t("g_exp"), inr(g.expenses_cash), "red")
        + row("= " + t("g_expected"), inr(g.expected));
      if (g.counted != null) {
        const d = g.diff, ok = Math.abs(d) < 0.01;
        body += row(t("g_counted"), inr(g.counted)) +
          `<div class="mark ${ok ? "mark-ok" : "mark-wrong"}">${ok ? t("g_match") : (d < 0 ? t("g_short", { d: inr(-d) }) : t("g_extra", { d: inr(d) }))}</div>`;
      }
      if (g.upi_received) body += `<div class="sub">${t("g_upi_note", { a: inr(g.upi_received) })}</div>`;
    }
    if ((g.expenses || []).length) {
      body += `<div class="dc-sub">${t("g_exp_total")}</div>` + g.expenses.map((x) => `<div class="dc-row"><span>${esc(catLabel(x.category))}${x.note ? " · " + esc(x.note) : ""} <small class="muted">${x.method === "upi" ? "UPI" : t("cash")}</small></span>
        <span><b class="red">${inr(x.amount)}</b> <button class="chip-add" data-xrev="${x.id}" aria-label="cancel">✕</button></span></div>`).join("");
    }
    $("#gallaBox").innerHTML = `<div class="receipt galla-card"><header><span class="who">💰 ${t("g_title")}</span>
      <span class="pill">${t("g_exp_total")}: ${inr(g.expenses_total)}</span></header>
      <div class="body day-card">${body}</div>
      <div class="actions"><button id="gOpen">${t("g_btn_open")}</button><button id="gCount">${t("g_btn_count")}</button>
      <button id="gExp">${t("g_btn_exp")}</button></div></div>`;
    $$("#gallaBox [data-xrev]").forEach((btn) => btn.addEventListener("click", async () => {
      if (!confirm(t("g_cancel_q"))) return;
      try { await api(`/api/expenses/${btn.dataset.xrev}/reverse`, { method: "POST" }); refreshAll(true); }
      catch (e) { toast(e.message); }
    }));
    $("#gOpen").addEventListener("click", async () => {
      const v = await askNumber(t("g_ask_open")); if (v == null) return;
      try { renderGalla(await api("/api/galla", { method: "POST", body: JSON.stringify({ kind: "open", amount: v }) })); toast("✓"); }
      catch (e) { toast(e.message); }
    });
    $("#gCount").addEventListener("click", async () => {
      const v = await askNumber(t("g_ask_count")); if (v == null) return;
      showTab("talk"); send(`galle mein ${v} hai`, { typed: true, button: true });
    });
    $("#gExp").addEventListener("click", async () => {
      const v = await askValue(t("g_ask_exp")); if (!v) return;
      showTab("talk"); send(`kharcha ${v}`, { typed: true, button: true });
    });
  }
  function highlightReminders(ids) {
    setTimeout(() => {
      $$("#remindList .remind-card").forEach((li) => li.classList.remove("hl"));
      (ids || []).forEach((id) => { const b = document.querySelector(`#remindList [data-rid="${id}"]`); if (b) b.classList.add("hl"); });
      const first = document.querySelector("#remindList .hl"); if (first) first.scrollIntoView({ behavior: "smooth", block: "center" });
    }, 300);
  }
  // the end-of-day report: a preview the shopkeeper can change before it goes to WhatsApp (to their own number)
  function addSelfSummary(a) {
    const el = document.createElement("div");
    el.className = "msg bot receipt-msg report-msg";
    el.innerHTML = `<div class="report-h">🧾 ${esc(t("day_title"))}</div>
      <textarea class="msgprev msg-edit report-text" rows="${Math.min(18, msgRows(a.message) + 2)}"
        aria-label="${esc(t("day_title"))}">${esc(a.message)}</textarea>
      <div class="sub msg-edit-hint">${esc(t("msg_edit_hint"))}</div>
      <div class="cust-actions"><a class="wa" target="_blank" rel="noopener" href="${esc(a.whatsapp_url)}">${t("wa_me")}</a>
        <button type="button" class="copy-report">${esc(t("copy"))}</button></div>`;
    const ta = el.querySelector("textarea"), link = el.querySelector("a.wa");
    ta.addEventListener("input", () => { link.href = withText(link.href, ta.value); });
    el.querySelector(".copy-report").addEventListener("click", async () => {
      try { await navigator.clipboard.writeText(ta.value); toast(t("copied")); } catch { toast(t("copy_fail")); }
    });
    $("#chat").appendChild(el); scrollBottom();
  }
  function addEntryReceipt(r) {
    const el = document.createElement("div");
    el.className = "msg bot receipt-msg";
    el.textContent = r.message;
    const box = document.createElement("div");
    box.className = "cust-actions";
    box.innerHTML = `<a class="wa" target="_blank" rel="noopener" href="${esc(r.whatsapp_url)}"${r.has_phone ? "" : ` data-askphone="${r.customer_id}" data-label="${esc(r.label)}"`}>${t("receipt_wa")}</a>
      <button class="ghost" type="button">${t("copy_link")}</button>`;
    box.querySelector("button").addEventListener("click", () => {
      navigator.clipboard && navigator.clipboard.writeText(r.hisaab_url).then(() => toast(t("copied")), () => toast(t("copy_fail")));
    });
    el.appendChild(box);
    $("#chat").appendChild(el); scrollBottom();
  }
  function renderQuestions(list) {
    $("#qCount").textContent = list.length || "";
    const box = $("#questionBox");
    if (!list.length) { box.innerHTML = ""; return; }
    box.innerHTML = `<div class="section-head"><h2>❓ ${t("questions")}</h2></div><ul class="list">` + list.map((q) => {
      const e = q.entry;
      return `<li class="row q-card"><div style="flex:1">
        <div style="display:flex;justify-content:space-between"><span class="name">${esc(q.customer_label)}</span>
        <span class="amt ${e.effect > 0 ? "due" : "adv"}">${inr(e.amount)}</span></div>
        <div class="sub">#${e.id} · ${esc(typeLabel(e.type))}${e.item ? " · " + esc(e.item) : ""} · ${when(e.created_at)}</div>
        <div class="mark mark-wrong">${t("q_said")}${q.note ? `: “${esc(q.note)}”` : ""}</div>
        <div class="cust-actions"><button class="ghost" data-q="${q.id}" data-a="kept">${t("q_keep")}</button>
        <button class="ghost danger" data-q="${q.id}" data-a="reversed">${t("q_reverse")}</button>
        ${e.bill_id ? `<span class="sub">${t("q_bill_note")}</span>` : `<button class="ghost" data-q="${q.id}" data-a="corrected">${t("q_correct")}</button>`}</div>
      </div></li>`;
    }).join("") + "</ul>";
    box.querySelectorAll("[data-q]").forEach((b) => b.addEventListener("click", async () => {
      const body = { action: b.dataset.a };
      if (body.action === "corrected") {
        const v = await askNumber(t("q_amount"));
        if (!(v > 0)) return;
        body.amount = v;
      }
      try { await api(`/api/questions/${b.dataset.q}`, { method: "POST", body: JSON.stringify(body) }); toast(t("q_done")); refreshAll(true); }
      catch (e) { toast(e.message); }
    }));
  }
  // credit limit: a tag when someone already owes more than their limit
  function limTag(c) {
    return c.limit && c.balance > c.limit ? ` <span class="tag-limit">${esc(t("lim_tag"))}</span>` : "";
  }
  function ageTag(r) {
    if (!r.age_days || r.age === "new") return "";
    return `<span class="tag-age age${r.age}">${esc(t("age_days", { n: r.age_days }))}</span>`;
  }
  function renderCustomers(list) {
    const ul = $("#custList");
    if (!list.length) { ul.innerHTML = `<li class="empty">${t("no_customers")}</li>`; return; }
    ul.innerHTML = list.map((c) => `<li class="row clickable" data-cid="${c.id}">
      <span class="av" aria-hidden="true">${esc((c.name || "?").trim().charAt(0).toUpperCase())}</span><div class="row-main"><div class="name">${esc(c.name)}${c.nickname ? ` <span class="muted">(${esc(c.nickname)})</span>` : ""}${c.verified ? "" : ` <span class="tag-new">${esc(t("new_account"))}</span>`} ${vaadaTag(c.promise)}${limTag(c)}</div>
      <div class="sub">${c.phone ? "📱 " + esc(c.phone.slice(0, 5) + " " + c.phone.slice(5)) : `<button class="chip-add" data-addphone="${c.id}">${t("add_phone")}</button>`} ${c.last_at ? " · " + when(c.last_at) : ""}</div></div>
      ${balHTML(c.balance)}</li>`).join("");
    ul.querySelectorAll("[data-cid]").forEach((li) => li.addEventListener("click", (ev) => {
      const add = ev.target.closest("[data-addphone]");
      if (add) return addPhone(+add.dataset.addphone);
      openCustomer(+li.dataset.cid);
    }));
  }
  function addPhone(cid) { askPhone({ cid }); }

  // A customer without a number: before a WhatsApp message goes out, ask for the number once.
  // Saved, it opens that customer's chat directly every time after. "Send without number" keeps the
  // old way (pick the contact in WhatsApp). With no url, the box only saves the number.
  let PA = null;
  function askPhone({ cid, label, url }) {
    const c = (S.customers || []).find((x) => x.id === cid);
    PA = { cid, url };
    $("#paTitle").textContent = t("pa_title", { name: label || (c && c.label) || "" });
    $("#paNote").hidden = !url;
    $("#paSave").textContent = url ? t("pa_save_send") : t("pa_save");
    $("#paSkip").hidden = !url;
    $("#paPhone").value = ""; $("#paErr").textContent = "";
    $("#phoneAsk").showModal();
    setTimeout(() => $("#paPhone").focus(), 50);
  }
  function waTo(url, phone) { return phone && !/[?&]phone=/.test(url) ? url.replace("/send?", `/send?phone=91${phone}&`) : url; }
  $("#paForm").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const v = $("#paPhone").value.replace(/\D/g, "").slice(-10);
    if (!/^[6-9]\d{9}$/.test(v)) { $("#paErr").textContent = t("phone_bad"); return; }
    const { cid, url } = PA || {};
    if (url) window.open(waTo(url, v), "_blank", "noopener");   // open now, while the tap still counts
    $("#phoneAsk").close();
    try {
      await api(`/api/customers/${cid}`, { method: "PATCH", body: JSON.stringify({ phone: v }) });
      toast(t("phone_saved")); refreshAll();
      if ($("#custSheet").open) openCustomer(cid);
    } catch (e) { toast(e.message); }
  });
  $("#paSkip").addEventListener("click", () => {
    if (PA && PA.url) window.open(PA.url, "_blank", "noopener");
    $("#phoneAsk").close();
  });
  // every WhatsApp button for a customer without a number carries data-askphone
  document.addEventListener("click", (ev) => {
    const a = ev.target.closest("a.wa[data-askphone]");
    if (!a) return;
    ev.preventDefault();
    askPhone({ cid: +a.dataset.askphone, label: a.dataset.label, url: a.href });
  });
  function renderReminders(list) {
    $("#remindCount").textContent = list.length || "";
    const nToday = list.filter((r) => r.promise && r.promise.status === "due_today").length;
    const nMissed = list.filter((r) => r.promise && r.promise.status === "missed").length;
    const strip = $("#vaadaStrip");
    strip.hidden = !(nToday || nMissed);
    strip.textContent = [nToday ? `🤝 ${t("v_today")}: ${nToday}` : "", nMissed ? `⚠ ${t("v_missed")}: ${nMissed}` : ""]
      .filter(Boolean).join("  ·  ");
    const ul = $("#remindList");
    if (!list.length) { ul.innerHTML = `<li class="empty">${t("nobody_owes")}</li>`; return; }
    ul.innerHTML = list.map((r) => `<li class="row remind-card" data-rid="${r.customer_id}">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px"><span class="name">${esc(r.label)}${r.phone ? "" : ` <button class="chip-add no-phone" data-addphone="${r.customer_id}">📱 ${t("no_phone_tag")}</button>`}</span>${balHTML(r.balance)}</div>
      ${r.promise || ageTag(r) || limTag(r) ? `<div class="tags">${r.promise ? vaadaTag(r.promise) : ""} ${ageTag(r)}${limTag(r)}</div>` : ""}
      <textarea class="msgprev msg-edit ${r.lang === "ta" ? "ta" : ""}" data-msg="${r.customer_id}" rows="${msgRows(r.message)}"
        aria-label="${esc(t("msg_preview"))}">${esc(r.message)}</textarea>
      <div class="btns"><a class="wa" href="${esc(r.whatsapp_url)}" target="_blank" rel="noopener"${r.phone ? "" : ` data-askphone="${r.customer_id}" data-label="${esc(r.label)}"`}>${t("wa_send")}</a>
      ${r.qr_url ? `<button class="ghost" data-share="${r.customer_id}">${t("share_qr")}</button>` : ""}
      <button class="ghost" data-copy="${esc(r.message)}">${t("copy")}</button></div>
      </li>`).join("");
    ul.querySelectorAll("[data-addphone]").forEach((b) => b.addEventListener("click", () => askPhone({ cid: +b.dataset.addphone, label: list.find((r) => String(r.customer_id) === b.dataset.addphone)?.label })));
    ul.querySelectorAll("textarea[data-msg]").forEach((ta) => ta.addEventListener("input", () => {
      const r = list.find((x) => String(x.customer_id) === ta.dataset.msg);
      if (r) r.message = ta.value;                                  // used by "share with QR"
      const li = ta.closest("li");
      const a = li.querySelector("a.wa"); if (a) a.href = withText(a.href, ta.value);
      const cp = li.querySelector("[data-copy]"); if (cp) cp.dataset.copy = ta.value;
    }));
    ul.querySelectorAll("[data-copy]").forEach((b) => b.addEventListener("click", () => {
      navigator.clipboard && navigator.clipboard.writeText(b.dataset.copy).then(() => toast(t("copied")), () => toast(t("copy_fail")));
    }));
    ul.querySelectorAll("[data-share]").forEach((b) => b.addEventListener("click", () => {
      shareWithQr(list.find((r) => String(r.customer_id) === b.dataset.share));
    }));
  }

  // On a phone, share the UPI QR image together with the message (pick WhatsApp in the share sheet).
  // Where files cannot be shared (most computers), open WhatsApp with the message: it has the pay link.
  async function shareWithQr(r) {
    if (!r) return;
    try {
      const blob = await (await fetch(r.qr_url)).blob();
      const file = new File([blob], `upi-qr-${r.customer_id}.png`, { type: "image/png" });
      if (navigator.canShare && navigator.canShare({ files: [file] })) {
        await navigator.share({ files: [file], text: r.message });
        return;
      }
    } catch (e) {
      if (e && e.name === "AbortError") return;      // the shopkeeper closed the share sheet
    }
    toast(t("share_fallback"));
    window.open(r.whatsapp_url, "_blank", "noopener");
  }
  function renderEntries(list) {
    const ul = $("#entryList");
    if (!list.length) { ul.innerHTML = `<li class="empty">${t("no_entries")}</li>`; return; }
    ul.innerHTML = list.map((e) => {
      const cls = e.type === "reversal" ? "reversal" : e.reversed_by ? "reversed" : "";
      const note = e.type === "reversal" ? t("reverses", { id: e.reverses_id }) : e.reversed_by ? t("reversed_by", { id: e.reversed_by }) : "";
      const sign = e.effect > 0 ? "+" : e.effect < 0 ? "−" : "";
      return `<li class="row ${cls}${e.bill_id ? " clickable-bill" : ""}" ${e.bill_id ? `data-bill="${e.bill_id}"` : ""}><div>
        <div class="name">#${e.id} · ${esc(e.customer_name || t("cash"))}${e.customer_nickname ? ` (${esc(e.customer_nickname)})` : ""}</div>
        <div class="sub">${esc(typeLabel(e.type))}${e.quantity != null ? " · " + e.quantity + " " + esc(e.unit || "") : ""}${e.item ? " " + esc(e.item) : ""} · ${when(e.created_at)} ${note ? "· " + note : ""}</div>${markHTML(e.customer_mark)}
        ${e.transcript ? `<div class="quote">“${esc(e.transcript)}”</div>` : ""}</div>
        <span class="amt ${e.effect > 0 ? "due" : e.effect < 0 ? "adv" : "zero"}">${sign}${inr(e.amount)}</span></li>`;
    }).join("");
    ul.querySelectorAll("[data-bill]").forEach((li) => li.addEventListener("click", () => openBill(+li.dataset.bill)));
  }

  // ---------------------------------------------------------------- stock tab
  function renderSales(s) {
    if (!s) return;
    $("#salesStrip").innerHTML = [[t("today_sales"), s.total], [t("cash"), s.cash], ["UPI", s.upi], [t("udhaar"), s.udhaar]]
      .map(([k, v]) => `<div><small>${esc(k)}</small><b>${inr(v)}</b></div>`).join("");
  }
  function renderProducts() {
    const list = S.products || [];
    const low = list.filter((p) => p.low).length;
    $("#lowCount").textContent = low || "";
    const q = ($("#stockSearch").value || "").trim().toLowerCase();
    const shown = list.filter((p) => !q || [p.label, p.category, p.brand, p.aliases].join(" ").toLowerCase().includes(q))
      .sort((a, b) => (b.low - a.low) || a.label.localeCompare(b.label));
    // stock valuation at cost, weighted average method; items never bought with a cost are counted apart
    const valued = list.filter((p) => p.value != null);
    const noCost = list.filter((p) => p.avg_cost == null && p.counted !== false && p.stock > 0).length;
    const sv = $("#stockValue");
    sv.hidden = !valued.length;
    if (valued.length) {
      sv.innerHTML = `<span>${esc(t("sv_title"))}</span><b>${inr(Math.round(valued.reduce((a, p) => a + p.value, 0)))}</b>
        <small>${esc(t("sv_method"))}${noCost ? " · " + esc(t("sv_nocost", { n: noCost })) : ""}</small>`;
    }
    const ul = $("#productList");
    if (!shown.length) { ul.innerHTML = `<li class="empty">${t("no_products")}</li>`; return; }
    ul.innerHTML = shown.map((p) => `<li class="row clickable" data-pid="${p.id}">
      <div><div class="name">${esc(p.label)}${p.low ? `<span class="tag-low">${t("low")}</span>` : ""}</div>
      <div class="sub">${p.price ? `<b>${inr(p.price)}</b>/${esc(UNIT_T(p.unit) || "1")} · ` : ""}${p.avg_cost ? `${esc(t("sv_cost"))} ${inr(p.avg_cost)} · ` : ""}${esc(p.category)}${p.brand ? " · " + esc(p.brand) : ""}</div></div>
      <div style="display:flex;align-items:center"><div class="stock-qty ${p.low ? "low" : ""}">${p.counted === false
        ? `<small>${esc(t("not_counted"))}</small>` : (p.stock < 0
          // more was sold than the book showed: never a minus on screen, ask for a count instead
          ? `<b>0</b><small class="recount">${esc(t("recount"))}</small>`
          : `<b>${+(+p.stock).toFixed(3)}</b><small>${esc(UNIT_T(p.unit))}</small>`)}</div>
      <button class="edit-btn" data-edit="${p.id}" aria-label="${esc(t("edit"))}" title="${esc(t("edit"))}">✏️</button>
      <button class="plus" data-plus="${p.id}" aria-label="${esc(t("p_stock_in"))}">+</button></div></li>`).join("");
    ul.querySelectorAll("[data-pid]").forEach((li) => li.addEventListener("click", (ev) => {
      const plus = ev.target.closest("[data-plus]");
      openProduct(+li.dataset.pid, !!plus);
    }));
  }
  $("#stockSearch").addEventListener("input", renderProducts);

  // ---------------------------------------------------------------- supplier khata: what the shop owes wholesalers
  const supWithPhone = () => (S.sups || []).filter((x) => x.phone);
  // WhatsApp links: api.whatsapp.com/send, not wa.me -- wa.me redirects there and on desktop the redirect broke
  // emoji ("Namaste Anu ji 🙏" arrived as "Namaste Anu ji �"); on a phone this link opens the app just the same
  function WA(phone, text) {
    return "https://api.whatsapp.com/send?" + (phone ? "phone=91" + phone + "&" : "") + "text=" + encodeURIComponent(text);
  }
  // a WhatsApp link with its message replaced by what the shopkeeper edited
  const withText = (href, text) => /[?&]text=/.test(href) ? href.replace(/([?&]text=)[^&]*/, "$1" + encodeURIComponent(text))
    : href + (href.includes("?") ? "&" : "?") + "text=" + encodeURIComponent(text);
  const msgRows = (m) => Math.min(12, Math.max(3, String(m || "").split("\n").length + 1));
  const waLink = (phone, text) => WA(phone, text);
  function loadSuppliers() { api("/api/suppliers").then(renderSuppliers).catch(() => {}); }
  function supDueTag(x) {
    if (!x.balance || !x.due_date) return "";
    return x.overdue ? `<span class="tag overdue">⚠ ${esc(t("sup_overdue"))} · ${esc(fmtDate(x.due_date))}</span>`
      : `<span class="tag due">⏰ ${esc(t("sup_due_on", { d: fmtDate(x.due_date) }))}</span>`;
  }
  // ---------------------------------------------------------------- GST: 15 characters + the official check character
  const GST_CH = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ";
  function gstClean(v) { return String(v || "").replace(/[\s-]/g, "").toUpperCase(); }
  function gstShape(v) {
    v = gstClean(v);
    if (!/^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$/.test(v)) return false;
    const st = +v.slice(0, 2);
    return (st >= 1 && st <= 38) || st === 97 || st === 99;
  }
  function gstOk(v) {
    v = gstClean(v);
    if (!gstShape(v)) return false;
    let total = 0;
    for (let i = 0; i < 14; i++) { const p = GST_CH.indexOf(v[i]) * (i % 2 ? 2 : 1); total += Math.floor(p / 36) + (p % 36); }
    return GST_CH[(36 - (total % 36)) % 36] === v[14];
  }
  function gstVerifyUrl() { return (S.shop && S.shop.gst_verify_url) || "https://services.gst.gov.in/services/searchtp"; }
  // the portal cannot be pre-filled from outside: the number is copied so it is one paste there
  function gstVerifyLink(g) {
    return `<a class="gst-verify" target="_blank" rel="noopener" href="${esc(gstVerifyUrl())}" data-gst="${esc(g)}">${esc(t("gst_verify"))}</a>`;
  }
  document.addEventListener("click", (ev) => {
    const a = ev.target.closest && ev.target.closest("a.gst-verify");
    if (!a) return;
    try { navigator.clipboard.writeText(a.dataset.gst); toast(t("gst_copied")); } catch (e) { /* no clipboard */ }
  });
  function gstHint(input, hint) {
    const v = gstClean(input.value);
    hint.textContent = !v ? "" : (gstOk(v) ? t("gst_ok") : gstShape(v) ? t("gst_warn") : (v.length >= 15 ? t("gst_bad") : ""));
    hint.className = "gst-hint " + (v && gstOk(v) ? "ok" : gstShape(v) ? "warn" : "bad");
  }
  // the stock tab: how much of the stock comes from suppliers with a GSTIN
  function renderGstBox() {
    const box = $("#gstBox");
    if (!box) return;
    const sups = S.sups || [];
    const ok = sups.filter((x) => x.gst_ok).length;
    box.hidden = false;
    box.innerHTML = `<b>${esc(t("gst_stock_h"))}</b> <span>${esc(sups.length && ok ? t("gst_stock_n", { n: ok, ok: sups.length }) : t("gst_stock_none"))}</span>
      <button type="button" class="link" id="gstGo">${esc(t("gst_stock_go"))}</button>`;
    $("#gstGo").addEventListener("click", () => showTab("supplier"));
  }

  function renderSuppliers(d) {
    S.sups = d.suppliers || [];
    renderGstBox();
    const badge = $("#supDue");
    if (badge) badge.textContent = d.due.length || "";
    const head = $("#supHead");
    if (!head) return;
    head.innerHTML = `<div class="sup-total"><span>${esc(t("sup_total_h"))}</span><b>${inr(d.total)}</b>
      <small>${esc(t("sup_count", { n: S.sups.length }))}</small></div>`;
    $("#supDueBox").innerHTML = d.due.length ? `<div class="sup-due"><b>${esc(t("sup_due_h"))}</b> ${d.due.map((x) =>
      `<span>${esc(x.name)} ${inr(x.balance)} · ${esc(x.overdue ? t("sup_overdue") : t("sup_due_on", { d: fmtDate(x.due_date) }))}</span>`).join("")}</div>` : "";
    $("#supList").innerHTML = S.sups.length ? S.sups.map((x) => `<li class="row sup-row clickable" data-sid="${x.id}">
        <span class="av av-sup" aria-hidden="true">${esc((x.name || "?").trim().charAt(0).toUpperCase())}</span><div class="row-main"><span class="name">${esc(x.name)}</span> ${supDueTag(x)}
        <span class="sub">${x.phone ? "📱 " + esc(x.phone) : ""}${x.upi ? " · UPI" : ""}${x.gstin ? ` · <span class="gst-badge${x.gst_ok ? "" : " warn"}">${esc(t("gst_badge"))} ${x.gst_ok ? "✓" : "⚠"}</span>` : ""}</span></div>
        <b class="amt ${x.balance ? "debt" : ""}">${x.balance ? inr(x.balance) : esc(t("sup_clear"))}</b></li>
        <li class="sup-detail" id="supD${x.id}" hidden></li>`).join("")
      : `<li class="empty">${esc(t("sup_none"))}</li>`;
    $$("#supList [data-sid]").forEach((li) => li.addEventListener("click", () => openSupplier(+li.dataset.sid)));
    if (S.supOpen) openSupplier(S.supOpen, true);
  }
  async function openSupplier(sid, keep) {
    const box = $("#supD" + sid);
    if (!box) return;
    if (!keep && !box.hidden) { box.hidden = true; S.supOpen = null; return; }
    $$(".sup-detail").forEach((b) => { if (b !== box) b.hidden = true; });
    S.supOpen = sid;
    const d = await api(`/api/suppliers/${sid}`).catch(() => null);
    if (!d) return;
    const x = d.supplier;
    const open = (S.buyItems || []).filter((i) => !i.bought && !i.removed);
    const upi = x.upi && x.balance ? `upi://pay?pa=${encodeURIComponent(x.upi)}&pn=${encodeURIComponent(x.name)}&am=${x.balance}&cu=INR` : "";
    const rows = d.entries.map((e) => `<li class="${e.undone ? "undone" : ""}"><span>${esc(fmtDate(e.created_at.slice(0, 10)))} ·
        ${esc(e.type === "goods" ? t("sup_goods") : t("sup_paid"))}${e.items.length ? " — " + esc(e.items.map((i) => `${i.name} ${qtyTxt(i.qty, i.unit)}`).join(", ")) : ""}
        ${e.due_date && e.type === "goods" && !(x.balance && e.due_date === x.due_date) ? `<small>(${esc(t("sup_due_on", { d: fmtDate(e.due_date) }))})</small>` : ""}</span>
        <b class="${e.type === "paid" ? "pos" : "debt"}">${e.type === "paid" ? "−" : "+"}${inr(e.amount)}</b>
        ${e.undone ? `<small>${esc(t("sup_undone"))}</small>` : `<button type="button" class="link" data-undo="${e.id}">${esc(t("sup_undo"))}</button>`}</li>`).join("");
    const gstLine = x.gstin ? `<div class="gst-line"><span class="gst-badge">${esc(t("gst_badge"))}</span> <code>${esc(x.gstin)}</code>
        <small class="gst-hint ${x.gst_ok ? "ok" : "warn"}">${esc(x.gst_ok ? t("gst_ok") : t("gst_warn"))}</small> ${gstVerifyLink(x.gstin)}</div>` : "";
    box.innerHTML = gstLine + `<div class="sup-actions">
        ${upi ? `<a class="ghost" href="${upi}">${esc(t("sup_pay_upi"))} ${inr(x.balance)}</a>` : ""}
        ${x.phone && open.length ? `<a class="ghost" target="_blank" rel="noopener" href="${waLink(x.phone, buyText(open))}">${esc(t("sup_send_list"))}</a>` : ""}
        ${x.phone ? `<a class="ghost" href="tel:${esc(x.phone)}">${esc(t("sup_call"))}</a>` : ""}</div>
      <form class="sup-rec" data-kind="paid"><span>${esc(t("sup_pay_rec"))}</span><input type="number" inputmode="decimal" min="1" placeholder="₹" required><button class="ghost">${esc(t("sup_write"))}</button></form>
      <form class="sup-rec" data-kind="goods"><span>${esc(t("sup_goods_rec"))}</span><input type="number" inputmode="decimal" min="1" placeholder="₹" required><button class="ghost">${esc(t("sup_write"))}</button></form>
      <details class="sup-edit"><summary>${esc(t("sup_edit"))}</summary><form class="sup-editf">
        <input name="phone" inputmode="tel" maxlength="14" value="${esc(x.phone || "")}" placeholder="${esc(t("sup_phone_ph"))}">
        <input name="upi" maxlength="60" value="${esc(x.upi || "")}" placeholder="${esc(t("sup_upi_ph"))}">
        <input name="gstin" maxlength="20" autocapitalize="characters" spellcheck="false" value="${esc(x.gstin || "")}" placeholder="${esc(t("gst_ph"))}"><small class="gst-hint"></small>
        <button class="ghost">${esc(t("sup_save"))}</button></form></details>
      <ul class="sup-hist">${rows || `<li class="empty">${esc(t("sup_clear"))}</li>`}</ul>`;
    box.hidden = false;
    box.querySelectorAll(".sup-rec").forEach((f) => f.addEventListener("submit", (ev) => {
      ev.preventDefault();
      const amount = +f.querySelector("input").value;
      if (!(amount > 0)) return;
      api(`/api/suppliers/${sid}/entries`, { method: "POST", body: JSON.stringify({ type: f.dataset.kind, amount }) })
        .then(() => loadSuppliers()).catch((e) => toast(e.message));
    }));
    box.querySelector(".sup-editf").addEventListener("submit", (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      const g = gstClean(fd.get("gstin"));
      if (g && !gstShape(g)) { toast(t("gst_bad")); return; }
      api(`/api/suppliers/${sid}`, { method: "PATCH", body: JSON.stringify({ phone: fd.get("phone"), upi: fd.get("upi"), gstin: g }) })
        .then(() => loadSuppliers()).catch((e) => toast(e.message));
    });
    const gi = box.querySelector('.sup-editf [name="gstin"]');
    gi.addEventListener("input", () => gstHint(gi, gi.nextElementSibling));
    box.querySelectorAll("[data-undo]").forEach((b) => b.addEventListener("click", () =>
      api(`/api/suppliers/entries/${b.dataset.undo}/undo`, { method: "POST" }).then(() => loadSuppliers()).catch((e) => toast(e.message))));
  }
  // a bank / UPI "credited" SMS copied on the phone: one tap pastes it, the app finds the customer and asks "जमा करूँ?"
  $("#smsPaste").addEventListener("click", async () => {
    let txt = "";
    try { txt = (await navigator.clipboard.readText()) || ""; } catch { /* no clipboard permission */ }
    if (txt.trim().length > 15) { showTab("talk"); return send(txt.trim(), { typed: true }); }
    toast(t("sms_hint"));
    showTab("talk"); $("#typeIn").focus();
  });
  $("#addSupplier").addEventListener("click", () => { const f = $("#supForm"); f.hidden = !f.hidden; if (!f.hidden) $("#supName").focus(); });
  $("#supForm").addEventListener("submit", (ev) => {
    ev.preventDefault();
    const g = gstClean($("#supGst").value);
    if (g && !gstShape(g)) { toast(t("gst_bad")); $("#supGst").focus(); return; }
    api("/api/suppliers", { method: "POST", body: JSON.stringify({ name: $("#supName").value, phone: $("#supPhone").value || null, upi: $("#supUpi").value || null, gstin: g || null }) })
      .then(() => { ev.target.reset(); $("#supGstHint").textContent = ""; ev.target.hidden = true; loadSuppliers(); }).catch((e) => toast(e.message));
  });
  $("#supGst").addEventListener("input", () => gstHint($("#supGst"), $("#supGstHint")));

  // "कल क्या लाना है": made from the last 7 days of sales; the shopkeeper changes it freely
  function loadBuy() { api("/api/buylist").then(renderBuy).catch(() => {}); }
  const num = (v) => String(+(+v).toFixed(3));
  function buyText(items) {
    const h = t("buy_h");
    return `${h.startsWith("🛒") ? h : "🛒 " + h}\n` + items.map((i) => `• ${i.name} — ${qtyTxt(i.qty, i.unit)}`).join("\n");
  }
  function renderBuy(d) {
    const box = $("#buyBox");
    if (!box) return;
    const items = (d.items || []).filter((i) => !i.removed);
    const open = items.filter((i) => !i.bought);
    S.buyItems = items;
    const why = (i) => i.sold != null
      ? t("buy_why", { d: d.days || 7, s: qtyTxt(i.sold, i.unit), l: qtyTxt(i.left || 0, i.unit) })
      : i.left != null ? t("buy_left", { l: qtyTxt(i.left, i.unit) }) : "";
    box.innerHTML = `<div class="section-head"><h2>${esc(t("buy_h"))}${open.length ? ` <span class="badge">${open.length}</span>` : ""} <button class="info-btn" type="button" data-tip="stock" aria-label="Help">ⓘ</button></h2>
        ${open.length ? `<span class="buy-send">${supWithPhone().length ? `<select id="buySup" aria-label="${esc(t("buy_send_to"))}"><option value="">${esc(t("sup_any"))}</option>${supWithPhone().map((x) => `<option value="${x.id}">${esc(x.name)}</option>`).join("")}</select>` : ""}<a class="ghost buy-share" id="buyShare" target="_blank" rel="noopener" href="${WA(null, buyText(open))}">${esc(t("buy_share"))}</a></span>` : ""}</div>
      <ul class="list buy-list">${items.length ? items.map((i) => `<li class="row buy-row${i.bought ? " done" : ""}${i.low ? " low" : ""}" data-bi="${i.id}">
        <label class="buy-tick"><input type="checkbox" data-bought ${i.bought ? "checked" : ""} aria-label="${esc(t("buy_bought"))}">
          <span><span class="name">${esc(i.name)}</span><span class="sub">${esc(i.bought ? "✓ " + t("buy_bought") : why(i))}</span></span></label>
        <span class="buy-qty"><button type="button" data-step="-1" aria-label="−">−</button><input type="number" inputmode="decimal" min="0" step="1" value="${num(i.qty)}" data-qty aria-label="${esc(i.name)}"><small>${esc(UNIT_T(i.unit || ""))}</small><button type="button" data-step="1" aria-label="+">+</button></span>
        <button type="button" class="buy-x" data-x aria-label="${esc(t("buy_remove"))}">✕</button></li>`).join("")
        : `<li class="empty">${esc(t("buy_none"))}</li>`}</ul>
      <form class="buy-add" id="buyAdd"><input id="buyName" maxlength="80" placeholder="${esc(t("buy_add_ph"))}" aria-label="${esc(t("buy_add_ph"))}">
        <input id="buyQty" type="number" inputmode="decimal" min="0" step="1" placeholder="1" aria-label="qty"><button class="ghost">${esc(t("buy_add"))}</button></form>
      <p class="note tip-src" data-tip-src="stock">${esc(t("buy_note", { d: d.days || 7 }))}</p>`;
    if (document.body.dataset.tab === "stock") tip("stock");
    // the list folds to one line ("What to buy 4 ›"): the stock is what the page is for; one tap opens it
    box.classList.toggle("collapsed", !store.get("kv_buy_open", false));
    const head = box.querySelector(".section-head h2");
    head.classList.add("buy-toggle");
    head.addEventListener("click", (ev) => {
      if (ev.target.closest(".info-btn")) return;
      const now = box.classList.toggle("collapsed");
      store.set("kv_buy_open", !now);
    });
    const call = (iid, method, body) => api(`/api/buylist/items/${iid}`, { method, body: body && JSON.stringify(body) })
      .then(renderBuy).catch((e) => toast(e.message));
    box.querySelectorAll("[data-bi]").forEach((li) => {
      const iid = +li.dataset.bi;
      const q = li.querySelector("[data-qty]");
      li.querySelector("[data-bought]").addEventListener("change", (ev) => call(iid, "PATCH", { bought: ev.target.checked }));
      q.addEventListener("change", () => call(iid, "PATCH", { qty: Math.max(0, +q.value || 0) }));
      li.querySelectorAll("[data-step]").forEach((b) => b.addEventListener("click", () =>
        call(iid, "PATCH", { qty: Math.max(0, (+q.value || 0) + +b.dataset.step) })));
      li.querySelector("[data-x]").addEventListener("click", () => call(iid, "DELETE"));
    });
    const bs = $("#buySup");
    if (bs) bs.addEventListener("change", () => {
      const sup = (S.sups || []).find((x) => String(x.id) === bs.value);
      $("#buyShare").href = waLink(sup && sup.phone, buyText(open));
    });
    $("#buyAdd").addEventListener("submit", (ev) => {
      ev.preventDefault();
      const name = $("#buyName").value.trim();
      if (!name) return;
      const qty = +$("#buyQty").value || null;
      api("/api/buylist/items", { method: "POST", body: JSON.stringify({ name, qty }) }).then(renderBuy)
        .catch((e) => toast(e.message));
    });
  }
  function renderBills(list) {
    const ul = $("#billList");
    if (!list.length) { ul.innerHTML = `<li class="empty">${t("no_bills")}</li>`; return; }
    ul.innerHTML = list.map((b) => `<li class="row clickable bill-row ${b.voided_at ? "voided" : ""}" data-bill="${b.id}">
      <div><div class="name">#${b.no || b.id} · ${esc(b.customer_label || t("walkin"))}</div>
      <div class="sub">${b.lines.length} ${t("items")} · <b>${esc(b.mode === "upi" ? "UPI" : b.mode === "cash" ? t("cash") : b.mode === "udhaar" ? t("udhaar") : t("part"))}</b> · ${when(b.created_at)}${b.voided_at ? " · " + t("cancelled") : ""}</div></div>
      <span class="amt">${inr(b.total)}</span></li>`).join("");
    ul.querySelectorAll("[data-bill]").forEach((li) => li.addEventListener("click", () => openBill(+li.dataset.bill)));
  }
  async function openBill(bid) {
    try {
      const b = await api(`/api/bills/${bid}`);
      $("#custBody").innerHTML = `<h2>🧾 ${t("bill")} #${b.no || b.id}${b.voided_at ? ` <span class="tag-low">${t("cancelled")}</span>` : ""}</h2>
        <div class="bill-meta">${esc(b.customer_label || t("walkin"))} · ${new Date(b.created_at).toLocaleString("en-IN")}</div>
        <table class="bill-lines">${lineRows(b.lines.map((l, i) => ({ ...l, n: i + 1 })))}</table>
        <div class="bill-total"><span>${t("total")}</span><b>${inr(b.total)}</b></div>
        ${payLine({ total: b.total, pay: { paid: b.paid, method: b.method, customer_label: b.customer_label } })}
        <div class="cust-actions"><a class="wa" target="_blank" rel="noopener" href="${WA(b.customer_phone || null, billText(b))}">${t("share_bill")}</a>
        <button class="ghost" id="billPdf" type="button">${t("inv_pdf")}</button>
        ${b.voided_at ? "" : `<button class="ghost danger" id="voidBill">${t("void_btn")}</button>`}</div>
        <p class="note">${t("void_note")}</p>`;
      $("#billPdf").addEventListener("click", () => shareInvoice(b));
      const vb = $("#voidBill");
      if (vb) vb.addEventListener("click", async () => {
        if (!confirm(t("void_q"))) return;
        try { await api(`/api/bills/${bid}/void`, { method: "POST" }); toast(t("bill_voided")); openBill(bid); refreshAll(true); }
        catch (e) { toast(e.message); }
      });
      const dlg = $("#custSheet");
      if (!dlg.open) dlg.showModal();
    } catch (e) { toast(e.message); }
  }

  // product add / edit / stock in
  let editing = null;
  function syncUnit() {
    const loose = ["kg", "l"].includes($("#pUnit").value);
    $("#pSizeBox").hidden = loose;
  }
  $("#pUnit").addEventListener("change", syncUnit);
  async function openProduct(pid, focusStock) {
    editing = pid ? (S.products || []).find((p) => p.id === pid) : null;
    $("#productForm").reset();
    $("#catList").innerHTML = [...new Set((S.products || []).map((p) => p.category))].map((c) => `<option value="${esc(c)}">`).join("");
    $("#pTitle").textContent = editing ? editing.label : t("new_product");
    $("#pCountBox").hidden = !editing;
    $("#pMoves").innerHTML = "";
    if (editing) {
      $("#pBrand").value = editing.brand || ""; $("#pName").value = editing.name; $("#pCat").value = editing.category;
      $("#pUnit").value = editing.unit; $("#pSize").value = editing.size || ""; $("#pSizeUnit").value = editing.size_unit || "";
      $("#pLow").value = editing.low_stock; $("#pAliases").value = editing.aliases || "";
      $("#pPrice").value = editing.price || "";
      $("#pCount").placeholder = String(editing.stock);
      loadMoves(pid);
    }
    syncUnit();
    $("#productSheet").showModal();
    if (focusStock) $("#pQtyIn").focus();
  }
  // every stock change of one item, newest first: what happened, why, and what was left after it
  function loadMoves(pid) {
    const p = (S.products || []).find((x) => x.id === pid);
    $("#pDamageBox").hidden = !p;
    api(`/api/products/${pid}/moves`).then((ms) => {
      const n = (v) => String(+(+v).toFixed(3));
      const what = (m) => (m.reason && m.reason !== "count" ? t("dmg_" + m.reason) : m.reason === "count" ? t("mv_count") : t("mv_" + m.kind))
        + (m.bill_id ? ` · ${t("tx_bill")} ${m.bill_id}` : "");
      $("#pMoves").innerHTML = !ms.length ? `<div class="moves"><b>${t("history")}</b><div class="sub muted">${t("mv_none")}</div></div>`
        : `<div class="moves"><b>${t("history")}</b><div class="mv-head"><span></span><span>${t("mv_change")}</span><span>${t("st_left")}</span></div>`
          + ms.map((m) => `<div class="mv-row${m.undone ? " tx-x" : ""}"><span><small class="muted">${when(m.created_at)}</small> ${esc(what(m))}${m.cost ? ` <small class="muted">${inr(m.cost)}</small>` : ""}${m.note && m.kind === "purchase" && !["form", "opening stock"].includes(m.note) && !m.note.startsWith("damage:") ? ` <small class="muted">· ${esc(m.note.slice(0, 40))}</small>` : ""}${
              (m.kind === "purchase" || m.kind === "adjust") && !m.bill_id && !m.entry_id && !m.undone
                ? ` <button type="button" class="link-btn" data-undo-move="${m.id}">↩ ${esc(t("undo_entry"))}</button>` : ""}</span>
            <b class="${m.qty < 0 ? "red" : "green"}">${m.qty > 0 ? "+" : ""}${n(m.qty)}</b><b>${p && p.counted ? n(m.after) : "?"}</b></div>`).join("")
          + "</div>";
      $("#pMoves").querySelectorAll("[data-undo-move]").forEach((b) => b.addEventListener("click", async () => {
        if (!confirm(t("undo_move_q"))) return;
        try {
          const r = await api(`/api/stock-moves/${b.dataset.undoMove}/undo`, { method: "POST" });
          toast(`↩ ${r.product.label}: ${qtyTxt(Math.max(r.product.stock, 0), r.product.unit)}`);
          editing = r.product; $("#pCount").placeholder = String(r.product.stock);
          await refreshAll(true);
          loadMoves(r.product.id);
        } catch (e) { toast(e.message); }
      }));
    }).catch(() => {});
  }
  $("#dSave").addEventListener("click", async () => {
    if (!editing) return;
    const qty = parseFloat($("#dQty").value);
    if (!(qty > 0)) { $("#dQty").focus(); return; }
    try {
      const r = await api(`/api/products/${editing.id}/damage`, { method: "POST", body: JSON.stringify({ qty, reason: $("#dReason").value }) });
      toast(`✓ ${r.product.label}: ${qtyTxt(Math.max(r.product.stock, 0), r.product.unit)}`);
      $("#dQty").value = ""; editing = r.product; $("#pCount").placeholder = String(r.product.stock);
      await refreshAll(true);
      loadMoves(r.product.id);
    } catch (e) { toast(e.message); }
  });
  $("#addProduct").addEventListener("click", () => openProduct(null));
  // quantity, rate and total: fill any two and the third is worked out
  function linkRateTotal(qSel, rSel, tSel) {
    let last = null;
    const q = $(qSel), r = $(rSel), tt = $(tSel);
    const v = (el) => (el.value === "" ? null : parseFloat(el.value));
    const calc = () => {
      const qty = v(q);
      if (!(qty > 0)) return;
      if (last === "rate" && v(r) != null) tt.value = +(qty * v(r)).toFixed(2);
      else if (last === "total" && v(tt) != null) r.value = +(v(tt) / qty).toFixed(2);
      else if (v(r) != null) tt.value = +(qty * v(r)).toFixed(2);
      else if (v(tt) != null) r.value = +(v(tt) / qty).toFixed(2);
    };
    r.addEventListener("input", () => { last = "rate"; calc(); });
    tt.addEventListener("input", () => { last = "total"; calc(); });
    q.addEventListener("input", calc);
  }
  linkRateTotal("#pQtyIn", "#pRate", "#pCost");

  // ---------------------------------------------------------------- purchase bill: a supplier's invoice typed in
  // Every line goes into stock (with its cost); the total goes on the supplier's khata, less what was paid now.
  function purLine() {
    const row = document.createElement("div");
    row.className = "pur-line";
    row.innerHTML = `<input class="pl-item" list="prodList" maxlength="60" required autocomplete="off" placeholder="${esc(t("pur_item_ph"))}">
      <input class="pl-qty" type="number" min="0" step="any" inputmode="decimal" required placeholder="${esc(t("p_qty_short"))}" aria-label="${esc(t("p_qty_short"))}">
      <input class="pl-rate" type="number" min="0" step="0.01" inputmode="decimal" placeholder="${esc(t("p_rate_short"))}" aria-label="${esc(t("p_rate_short"))}">
      <input class="pl-total" type="number" min="0" step="0.01" inputmode="decimal" placeholder="${esc(t("p_total_short"))}" aria-label="${esc(t("p_total_short"))}">
      <button type="button" class="pl-x" aria-label="${esc(t("remove"))}">✕</button>`;
    let last = null;
    const [it, q, r, tt] = ["pl-item", "pl-qty", "pl-rate", "pl-total"].map((c) => row.querySelector("." + c));
    const v = (el) => (el.value === "" ? null : parseFloat(el.value));
    const calc = () => {
      if (v(q) > 0) {
        if ((last === "rate" || v(tt) == null) && v(r) != null) tt.value = +(v(q) * v(r)).toFixed(2);
        else if (v(tt) != null) r.value = +(v(tt) / v(q)).toFixed(2);
      }
      purSum();
    };
    r.addEventListener("input", () => { last = "rate"; calc(); });
    tt.addEventListener("input", () => { last = "total"; calc(); });
    q.addEventListener("input", calc);
    it.addEventListener("change", () => {           // a known item: last purchase rate is a fair first guess
      const p = (S.products || []).find((x) => x.label === it.value.trim());
      if (p && !r.value && p.last_cost) { r.value = p.last_cost; last = "rate"; calc(); }
    });
    row.querySelector(".pl-x").addEventListener("click", () => { if ($$("#purLines .pur-line").length > 1) row.remove(); purSum(); });
    $("#purLines").appendChild(row);
    return row;
  }
  function purSum() {
    const tot = $$("#purLines .pl-total").reduce((a, el) => a + (parseFloat(el.value) || 0), 0);
    $("#purTotal").textContent = inr(+tot.toFixed(2));
    return tot;
  }
  async function openPurchase(supName) {
    $("#purchaseForm").reset();
    $("#purLines").innerHTML = "";
    purLine(); purLine();
    purSum();
    $("#prodList").innerHTML = (S.products || []).map((p) => `<option value="${esc(p.label)}">`).join("");
    try { if (!S.sups) S.sups = (await api("/api/suppliers")).suppliers || []; } catch { /* typed names still work */ }
    $("#supList").innerHTML = (S.sups || []).map((x) => `<option value="${esc(x.name)}">`).join("");
    if (supName) $("#purSup").value = supName;
    $("#purchaseSheet").showModal();
  }
  $("#addPurchase").addEventListener("click", () => openPurchase());
  $("#purAdd").addEventListener("click", () => purLine().querySelector(".pl-item").focus());
  $("#purchaseForm").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const lines = [];
    for (const row of $$("#purLines .pur-line")) {
      const name = row.querySelector(".pl-item").value.trim(), qty = parseFloat(row.querySelector(".pl-qty").value);
      if (!name && !row.querySelector(".pl-qty").value) continue;            // an empty spare row
      if (!name || !(qty > 0)) { toast(t("pur_fill")); row.querySelector(name ? ".pl-qty" : ".pl-item").focus(); return; }
      const p = (S.products || []).find((x) => x.label.toLowerCase() === name.toLowerCase() || x.name.toLowerCase() === name.toLowerCase());
      lines.push({ product_id: p ? p.id : null, name: p ? null : name, qty, amount: parseFloat(row.querySelector(".pl-total").value) || 0 });
    }
    if (!lines.length) { toast(t("pur_fill")); return; }
    const body = { supplier: $("#purSup").value.trim(), invoice_no: $("#purNo").value.trim() || null, lines,
      paid: parseFloat($("#purPaid").value) || 0 };
    try {
      const r = await api("/api/purchases", { method: "POST", body: JSON.stringify(body) });
      $("#purchaseSheet").close();
      toast(t("pur_saved", { n: r.items.length, name: r.supplier.name, bal: inr(r.supplier.balance) }));
      S.sups = null;
      refreshAll(true);
      if (typeof loadSuppliers === "function") loadSuppliers();
    } catch (e) { toast(e.message); }
  });
  $("#productForm").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const num = (sel) => ($(sel).value === "" ? null : parseFloat($(sel).value));
    const loose = ["kg", "l"].includes($("#pUnit").value);
    const body = {
      brand: $("#pBrand").value.trim() || null, name: $("#pName").value.trim(), category: $("#pCat").value.trim().toLowerCase(),
      unit: $("#pUnit").value, size: loose ? null : num("#pSize"), size_unit: loose ? null : ($("#pSizeUnit").value || null),
      low_stock: num("#pLow") ?? 5, aliases: $("#pAliases").value.trim() || null,
      price: num("#pPrice") ?? (editing && editing.price ? 0 : null),
    };
    const qin = num("#pQtyIn"), cost = num("#pCost"), count = num("#pCount");
    try {
      let p;
      if (editing) {
        p = await api(`/api/products/${editing.id}`, { method: "PATCH", body: JSON.stringify(body) });
        if (qin) p = (await api(`/api/products/${p.id}/stock`, { method: "POST", body: JSON.stringify({ qty: qin, cost, note: "form" }) })).product;
        if (count != null && Math.abs(count - p.stock) > 1e-9) {
          p = (await api(`/api/products/${p.id}/stock`, { method: "POST", body: JSON.stringify({ qty: count - p.stock, kind: "adjust", note: "count" }) })).product;
        }
      } else {
        p = await api("/api/products", { method: "POST", body: JSON.stringify({ ...body, opening_stock: qin || 0, cost }) });
      }
      $("#productSheet").close();
      toast(`✓ ${p.label}: ${qtyTxt(p.stock, p.unit)}`);
      refreshAll(true);
    } catch (e) { toast(e.message); }
  });
  // promise box in the customer sheet: current promise, record (shopkeeper only), add / remove
  function vaadaBox(c, d) {
    const a = d.promise, rec = d.promise_record || { kept: 0, total: 0 };
    if (c.balance <= 0 && !a && !rec.total) return "";
    const paid = a && a.paid_total > 0 ? ` · ${esc(t("v_paid", { p: inr(a.paid_total) }))}` : "";
    const cur = !a ? `<div class="muted">${esc(t("v_none"))}</div>`
      : `<div class="vcur">${vaadaTag({ status: a.status, due: a.due_date })} <b>${inr(a.amount)}</b>${paid}
          <button class="ghost small" id="vCancel">${esc(t("v_cancel"))}</button></div>`;
    const past = (d.promises || []).filter((p) => ["kept", "missed", "cancelled"].includes(p.status)).slice(-5).reverse()
      .map((p) => `<span class="vpast ${p.status}">${esc(fmtDate(p.due_date))} ${inr(p.amount)} · ${esc(t(p.status === "kept" ? "v_kept" : p.status === "missed" ? "v_missed_s" : "v_cancelled_s"))}</span>`).join("");
    return `<div class="vaada-box">
      <div class="vb-head"><b>🤝 ${esc(t("v_title"))}</b>${rec.total ? `<span class="vrec">${esc(t("v_record", { kept: rec.kept, total: rec.total }))}</span>` : ""}</div>
      ${cur}
      ${c.balance > 0 ? `<form id="vForm" class="vform">
        <label><span>${esc(t("v_when_q"))}</span><input type="date" id="vDue" min="${todayISO()}" required></label>
        <label><span>${esc(t("v_amount_opt"))}</span><input type="number" id="vAmt" min="1" step="0.01" inputmode="decimal" max="${c.balance}"></label>
        <button class="primary" type="submit">${esc(t("v_save"))}</button></form>
        ` : ""}
      ${past ? `<div class="vpast-list">${past}</div>` : ""}
    </div>`;
  }
  async function openCustomer(cid, reminderFirst, focus) {
    try {
      const d = await api(`/api/customers/${cid}`);
      const c = d.customer, r = d.reminder;
      const initial = (c.name || c.label || "?").trim().charAt(0).toUpperCase();
      $("#custBody").innerHTML = `<div class="cust-head cp-head">
          <div class="cp-avatar" aria-hidden="true">${esc(initial)}</div>
          <h2>${esc(c.label)}</h2>
          <div class="cp-phone">${c.phone ? "📱 " + esc(c.phone) : esc(t("no_phone"))}
            <button class="link-btn" id="editPhone">${c.phone ? t("change_phone") : t("add_phone")}</button></div>
          <div class="cp-bal">${balHTML(c.balance)}<small>${esc(t("balance"))}</small></div>
        </div>
        ${c.balance > 0 ? `<div class="cust-actions cp-bar">
          <a class="wa" href="${esc(r.whatsapp_url)}" target="_blank" rel="noopener"${c.phone ? "" : ` data-askphone="${c.id}" data-label="${esc(c.label)}"`}>${t("wa_reminder")}</a>
          ${r.qr_url ? `<button class="ghost" id="custShare">${t("share_qr")}</button>` : ""}
        </div>
        <details class="cp-msg"><summary>💬 ${esc(t("msg_preview"))}</summary>
          <textarea class="msgprev msg-edit ${r.lang === "ta" ? "ta" : ""}" id="custMsg" rows="${msgRows(r.message)}"
            aria-label="${esc(t("msg_preview"))}">${esc(r.message)}</textarea>
          <div class="sub msg-edit-hint">${esc(t("msg_edit_hint"))}</div></details>` : ""}
        ${vaadaBox(c, d)}
        <div class="limit-row"><span>${esc(t("lim_label"))}: <b>${c.limit ? inr(c.limit) : esc(t("lim_none"))}</b>${limTag(c)}</span>
          <button class="ghost" id="editLimit">${c.limit ? t("lim_change") : t("lim_set")}</button></div>
        <div class="hisaab-box"><div class="name">🔗 ${t("hisaab")} <button class="info-btn" type="button" data-tip="hisaab" aria-label="Help">ⓘ</button></div><div class="sub tip-src" data-tip-src="hisaab">${t("hisaab_note")}</div>
          ${d.hisaab.active || !d.hisaab.ever
            ? `<div class="cust-actions"><button class="ghost h-main" id="hShare">${t("hisaab_share")}</button></div>
              <details class="h-more"><summary>⋯ ${esc(t("more_opts"))}</summary><div class="cust-actions">
                ${d.hisaab.active ? `<button class="ghost" id="hCopy">${t("copy_link")}</button>` : ""}<a class="ghost" target="_blank" rel="noopener" href="/api/customers/${cid}/card">${t("hisaab_card")}</a>
                ${d.hisaab.active ? `<button class="ghost danger" id="hOff">${t("hisaab_off")}</button>` : ""}</div></details>`
            : `<div class="cust-actions"><span class="sub">${t("hisaab_is_off")}</span> <button class="ghost" id="hOn">${t("hisaab_on")}</button></div>`}</div>
        <h3 class="cp-sub">${esc(t("h_bahi"))}</h3>
        <ul class="list ledger">${d.entries.map((e) => `<li class="row ${e.type === "reversal" ? "reversal" : e.reversed_by ? "reversed" : ""}">
          <div><div class="name">${esc(typeLabel(e.type))}${e.item ? " · " + esc(e.item) : ""}</div><div class="sub">#${e.id} · ${when(e.created_at)}</div>${markHTML(e.customer_mark)}</div>
          <span class="amt ${e.effect > 0 ? "due" : e.effect < 0 ? "adv" : "zero"}">${e.effect > 0 ? "+" : e.effect < 0 ? "−" : ""}${inr(e.amount)}</span></li>`).join("") || `<li class="empty">${t("no_entries")}</li>`}</ul>`;
      $("#editLimit").addEventListener("click", async () => {
        const v = await askValue(t("lim_prompt", { name: c.label }), { numeric: true, value: c.limit ? String(c.limit) : "" });
        if (v === null) return;
        const n = Number(String(v).replace(/[^\d.]/g, ""));
        if (String(v).trim() && !(n >= 0)) return toast(t("lim_bad"));
        try {
          await api(`/api/customers/${cid}/limit`, { method: "POST", body: JSON.stringify({ limit: n || null }) });
          toast(n ? t("lim_saved", { limit: inr(n) }) : t("lim_removed")); refreshAll(); openCustomer(cid);
        } catch (e) { toast(e.message); }
      });
      $("#editPhone").addEventListener("click", async () => {
        if (!c.phone) return askPhone({ cid, label: c.label });
        const v = ((await askValue(t("phone_prompt"), { numeric: true, value: c.phone || "" })) || "").replace(/\D/g, "");
        if (!v) return;
        if (!/^[6-9]\d{9}$/.test(v)) return toast(t("phone_bad"));
        try { await api(`/api/customers/${cid}`, { method: "PATCH", body: JSON.stringify({ phone: v }) }); toast(t("phone_saved")); openCustomer(cid); refreshAll(); }
        catch (e) { toast(e.message); }
      });
      $("#custShare")?.addEventListener("click", () => shareWithQr(r));
      $("#custMsg")?.addEventListener("input", (ev) => {          // the edited text is what every button sends
        r.message = ev.target.value;
        const a = $("#custBody .cp-bar a.wa");
        if (a) a.href = withText(a.href, r.message);
      });
      $("#vForm")?.addEventListener("submit", async (ev) => {
        ev.preventDefault();
        const amt = $("#vAmt").value ? parseFloat($("#vAmt").value) : null;
        try {
          await api("/api/promises", { method: "POST", body: JSON.stringify({ customer_id: cid, due: $("#vDue").value, amount: amt }) });
          toast(t("v_saved")); openCustomer(cid); refreshAll();
        } catch (e) { toast(e.message); }
      });
      $("#vCancel")?.addEventListener("click", async () => {
        if (!confirm(t("v_cancel_q"))) return;
        try { await api(`/api/promises/${d.promise.id}/cancel`, { method: "POST" }); toast(t("v_removed")); openCustomer(cid); refreshAll(); }
        catch (e) { toast(e.message); }
      });
      const sendHisaab = async () => {
        const h = await api(`/api/customers/${cid}/hisaab`);
        const msg = t("hisaab_msg", { name: c.name.split(" ")[0], shop: (S.shop && S.shop.shop_name) || $("#shop").textContent, url: h.url });
        const url = WA(null, msg);
        if (!c.phone) return askPhone({ cid, label: c.label, url });
        window.open(waTo(url, c.phone), "_blank", "noopener");
        openCustomer(cid);
      };
      $("#hShare")?.addEventListener("click", sendHisaab);
      $("#hOn")?.addEventListener("click", async () => {
        try { await api(`/api/customers/${cid}/hisaab`, { method: "POST", body: JSON.stringify({ active: true }) }); await sendHisaab(); }
        catch (e) { toast(e.message); }
      });
      $("#hCopy")?.addEventListener("click", async () => {
        try { const h = await api(`/api/customers/${cid}/hisaab`); await navigator.clipboard.writeText(h.url); toast(t("copied")); }
        catch { toast(t("copy_fail")); }
      });
      $("#hOff")?.addEventListener("click", async () => {
        if (!confirm(t("hisaab_off_q"))) return;
        try { await api(`/api/customers/${cid}/hisaab`, { method: "POST", body: JSON.stringify({ active: false }) }); openCustomer(cid); }
        catch (e) { toast(e.message); }
      });
      const dlg = $("#custSheet");
      if (!dlg.open) dlg.showModal();
      if (focus === "hisaab") {
        // "Ramesh ko hisaab link bhejo": the link's button is brought into view and glows; one tap sends it
        const hb = $("#hShare") || $("#hOn");
        if (hb) { hb.scrollIntoView({ block: "center", behavior: "smooth" }); hb.classList.add("pulse-now"); hb.focus({ preventScroll: true }); }
      } else if (reminderFirst) dlg.querySelector(".wa")?.focus();
      if (focus !== "hisaab") tip("hisaab");
    } catch (e) { toast(e.message); }
  }

  // ---------------------------------------------------------------- manual form (fallback)
  function openForm(prefill) {
    const sel = $("#mCust");
    sel.innerHTML = `<option value="">${t("cash_choose")}</option>` +
      S.customers.map((c) => `<option value="${c.id}">${esc(c.label)}</option>`).join("") + `<option value="new">${t("new_customer")}</option>`;
    $("#mNewBox").hidden = true;
    $("#manualForm").reset();
    formGuard(null);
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
  $("#mCust").addEventListener("change", (e) => { $("#mNewBox").hidden = e.target.value !== "new"; formGuard(null); });
  // unusual-amount guard: the server refuses once with the usual range; the second Save confirms
  function formGuard(g) {
    S.formUnusual = !!g;
    const box = $("#mGuard"), btn = $("#manualForm button[type=submit]");
    box.hidden = !g;
    box.textContent = !g ? "" : g.scope === "default" ? t("g_form_big") : t("g_form", { range: `${inr(g.lo)}–${inr(g.hi)}` });
    btn.textContent = g ? t("g_save") : t("f_save");
    btn.classList.toggle("unusual", !!g);
  }
  ["#mAmount", "input[name=mType]"].forEach((sel) => $$(sel).forEach((el) => el.addEventListener("input", () => S.formUnusual && formGuard(null))));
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
      confirm_unusual: !!S.formUnusual,
    };
    try {
      const r = await api("/api/entries", { method: "POST", body: JSON.stringify(body) });
      formGuard(null);
      $("#formSheet").close();
      addMsg("sys", `${t("form_saved")} #${r.entry.id} ${inr(r.entry.amount)}`);
      refreshAll(true);
    } catch (e) {
      if (e.status === 409 && e.data && e.data.error === "unusual_amount") { formGuard(e.data.guard); $("#mAmount").focus(); return; }
      toast(e.message);
    }
  });
  $("#addManual").addEventListener("click", () => openForm(null));
  $("#closeDay").addEventListener("click", () => { showTab("talk"); send("dukaan band", { typed: true, button: true, label: btnLabel($("#closeDay")) }); });

  // ---------------------------------------------------------------- tabs, chips, settings
  // the logo and shop name take you home from any screen (the 🏠 tab does the same)
  document.querySelector(".top .brand").addEventListener("click", () => { $$("dialog[open]").forEach((d) => d.close()); showTab("talk"); });
  $("#homeBtn").addEventListener("click", () => { $$("dialog[open]").forEach((d) => d.close()); showTab("talk"); });
  function gstinOk(v) {
    const C = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ";
    if (!/^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$/.test(v)) return false;
    const st = +v.slice(0, 2);
    if (!((st >= 1 && st <= 38) || st === 97 || st === 99)) return false;
    let sum = 0;
    for (let i = 0; i < 14; i++) { const p = C.indexOf(v[i]) * (i % 2 ? 2 : 1); sum += Math.floor(p / 36) + (p % 36); }
    return C[(36 - (sum % 36)) % 36] === v[14];
  }
  function showTab(name) {
    const navName = name === "remind" ? "khata" : name;   // reminders live under खाते
    $$(".tab-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === navName));
    $$(".tab").forEach((t) => t.classList.toggle("active", t.id === "tab-" + name));
    document.body.dataset.tab = name;
    // a slim title bar per screen: बोलो keeps the shop's name, other screens show their own name
    const lbl = document.querySelector(`.tab-btn[data-tab="${navName}"] .nav-lbl`);
    $("#topTitle").textContent = name === "remind" ? t("h_remind") : lbl ? lbl.textContent : "";
    const sec = $("#tab-" + name);
    if (sec) { sec.classList.remove("enter"); void sec.offsetWidth; sec.classList.add("enter"); }
    window.scrollTo(0, 0);
    tip(name);
  }
  // ---------------------------------------------------------------- one-time tips
  // Each screen's explanation shows once, the first time it is opened; ⓘ shows it again.
  const TIP_KEY = { wake: "wake_intro" };
  let tipNow = null;
  function tipText(key) {
    const src = document.querySelector(`[data-tip-src="${key}"]`);
    return src ? src.textContent.trim() : TIP_KEY[key] ? t(TIP_KEY[key]) : "";
  }
  function tip(key, text, force) {
    if (!force && store.get("kv_tip_" + key, false)) return;
    const msg = text || tipText(key);
    if (!msg) return;
    // an open page (dialog) sits above everything else, so the tip goes inside it
    const host = document.querySelector("dialog[open]") || document.body;
    if ($("#tipPop").parentElement !== host) host.appendChild($("#tipPop"));
    tipNow = key;
    $("#tipText").textContent = msg;
    $("#tipPop").hidden = false;
  }
  function closeTip() {
    if (tipNow) store.set("kv_tip_" + tipNow, true);
    tipNow = null; $("#tipPop").hidden = true;
  }
  $("#tipOk").addEventListener("click", closeTip);
  // a tip never blocks the app: taps go through it (see CSS) and any tap outside "Got it" closes it, while the tap
  // still does its own job (on stage the open tip sat on the mic and the confirm buttons, and nothing worked)
  // the tip is a small dialog in the middle of a dimmed screen: "Got it" or a tap on the dim area closes it, and
  // that tap does nothing else (it never presses the mic or a button underneath by accident)
  $("#tipPop").addEventListener("click", (ev) => { if (!ev.target.closest(".tip-card")) closeTip(); });
  document.addEventListener("click", (ev) => {
    const b = ev.target.closest("[data-tip]");
    if (b) { ev.stopPropagation(); tip(b.dataset.tip, null, true); }
  });
  $$(".tab-btn").forEach((b) => b.addEventListener("click", () => showTab(b.dataset.tab)));
  $("#openRemind").addEventListener("click", () => showTab("remind"));
  // home: tap an example to try it, or the big mic to speak
  $$("[data-try]").forEach((b) => b.addEventListener("click", () => send(b.textContent.replace(/[“”"]/g, "").trim(), { typed: true })));
  // the mic sits in the middle of the bottom bar: from any screen it opens बोलो and listens there,
  // so the confirm card is always in front of the shopkeeper
  document.addEventListener("click", (e) => {
    if (e.target.closest("#mic") && document.body.dataset.tab !== "talk") showTab("talk");
  }, true);
  // a short buzz on taps, like an app (phones that allow it)
  document.addEventListener("click", (e) => {
    if (e.target.closest("button, .tab-btn, .row.clickable") && navigator.vibrate) { try { navigator.vibrate(8); } catch (_) {} }
  }, { passive: true });
  $("#remindBack").addEventListener("click", () => showTab("khata"));
  document.body.dataset.tab = "talk";
  function renderEngine() {
    const L = LANGS.find((x) => x.code === S.lang);
    const stt = sarvamMic() ? "Sarvam STT" : SR ? `browser STT (${speechLang()})` : "typing only";
    const nlu = S.features.llm ? `rules + ${S.features.llm_model}` : "built-in parser";
    $("#engine").textContent = `${L ? L.native : ""} · ${stt} · ${nlu}`;
    $("#engine").hidden = true;
  }
  $("#settingsBtn").addEventListener("click", () => {
    const f = S.features;
    $("#statusBox").innerHTML = [
      [t("st_stt"), sarvamMic() ? "Sarvam (server)" : SR ? t("browser_keyless") : t("unavailable"), sarvamMic()],
      [t("st_tts"), f.server_tts ? "Sarvam Bulbul" : t("browser_voice"), f.server_tts],
      [t("st_nlu"), f.llm ? `${t("rules_llm")} (${f.llm_model})` : t("rules_only"), f.llm],
    ].map(([k, v, ok]) => `<div>${k}: <b class="${ok ? "ok" : "off"}">${esc(v)}</b></div>`).join("");
    $("#sarvamMicRow").hidden = !f.stt_available || f.server_stt;
    renderProfile(); refreshPinState(); renderInstall();
    const sp = S.shop || {};
    $("#setShopAv").textContent = initials(sp.owner_name || sp.shop_name || "");
    $("#setShopName").textContent = sp.shop_name || "";
    $("#setShopOwner").textContent = [sp.owner_name, sp.mobile_masked ? "+91 " + sp.mobile_masked : ""].filter(Boolean).join(" · ");
    const LL = LANGS.find((x) => x.code === S.lang);
    $("#setLangVal").textContent = LL ? LL.native : "";
    api("/api/prefs").then((p) => { $("#askReceipt").checked = !!p.ask_receipt; }).catch(() => {});
    $("#settingsSheet").showModal();
  });

  $("#setShop").addEventListener("click", () => { $("#settingsSheet").close(); $("#profileBtn").click(); });
  // ---------------------------------------------------------------- shop profile, QR and logout
  function renderProfile() {
    const p = S.shop;
    if (!p) return;
    $("#avatarLetter").textContent = initials(p.owner_name || p.shop_name);
    const L = LANGS.find((x) => x.code === S.lang);
    $("#profileBox").innerHTML = `<div class="me-head">
        <div class="me-avatar">${esc(initials(p.owner_name || p.shop_name))}</div>
        <div><div class="me-shop">${esc(p.shop_name)}${p.is_demo ? ` <span class="tag-new">${t("demo_tag")}</span>` : ""}</div>
        <div class="sub">${esc(p.owner_name)}</div></div></div>
      <div class="me-qr"><img src="/api/me/qr.png?v=${encodeURIComponent(p.upi_id)}" alt="UPI QR ${esc(p.upi_id)}" width="168" height="168">
        <div class="sub">UPI: <b>${esc(p.upi_id)}</b></div></div>
      <dl class="me-list">
        <dt>📱</dt><dd>+91 ${esc(p.mobile_masked)}</dd>
        ${p.city ? `<dt>📍</dt><dd>${esc(p.city)}</dd>` : ""}
        ${p.email ? `<dt>✉️</dt><dd>${esc(p.email)}</dd>` : ""}
        <dt>🌐</dt><dd>${esc(L ? L.native : p.lang)}</dd>
      </dl>`;
    $("#meLang").textContent = `🌐 ${t("s_lang")}`;
    $("#editProfile").hidden = !!p.is_demo;
    $("#linkDevice").hidden = !!p.is_demo;          // the demo shop opens on any device already
    stopLink();
  }

  // Open this shop on another device (like WhatsApp Web): a 6-digit code, good for 5 minutes, once
  let linkT = null;
  function stopLink() { clearInterval(linkT); linkT = null; $("#linkBox").hidden = true; $("#linkBox").innerHTML = ""; }
  $("#linkDevice").addEventListener("click", async () => {
    try {
      const r = await api("/api/link/start", { method: "POST" });
      const box = $("#linkBox");
      const end = Date.now() + r.expires_in * 1000;
      box.hidden = false;
      box.innerHTML = `<div class="link-code">${r.code.slice(0, 3)} ${r.code.slice(3)}</div>
        <div class="sub">${esc(t("link_how", { n: S.shop.mobile_masked }))}</div>
        <div class="sub muted" id="linkLeft"></div>`;
      clearInterval(linkT);
      const tick = () => {
        const left = Math.max(0, Math.round((end - Date.now()) / 1000));
        if (!left) {
          clearInterval(linkT);
          box.innerHTML = `<div class="sub">${esc(t("link_gone"))}</div>`;
          return;
        }
        $("#linkLeft").textContent = t("link_left", { t: `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}` });
      };
      tick(); linkT = setInterval(tick, 1000);
    } catch (e) { toast(e.message); }
  });
  $("#meSheet").addEventListener("close", stopLink);
  function initials(name) {
    const parts = String(name || "").trim().split(/\s+/).filter(Boolean);
    const first = (w) => Array.from(w)[0] || "";
    return ((parts.length > 1 ? first(parts[0]) + first(parts[parts.length - 1]) : first(parts[0] || "?"))).toUpperCase();
  }
  $("#profileBtn").addEventListener("click", () => { renderProfile(); $("#meSheet").showModal(); });
  $("#meLang").addEventListener("click", () => { $("#meSheet").close(); openLangPicker(false); });
  $("#shareMyQr").addEventListener("click", async () => {
    const p = S.shop;
    const text = `${p.shop_name}\nUPI: ${p.upi_id}`;
    try {
      const blob = await (await fetch("/api/me/qr.png")).blob();
      const file = new File([blob], "upi-qr.png", { type: "image/png" });
      if (navigator.canShare && navigator.canShare({ files: [file] })) { await navigator.share({ files: [file], text }); return; }
    } catch { /* fall back */ }
    window.open(WA(null, text), "_blank", "noopener");
  });
  $("#editProfile").addEventListener("click", () => {
    const p = S.shop, f = $("#profileForm");
    ["owner_name", "shop_name", "city", "email", "upi_id", "gstin"].forEach((k) => { f.elements[k].value = p[k] || ""; });
    f.elements.upi_ok.checked = true;
    $("#profileErr").textContent = "";
    $("#meSheet").close();
    $("#profileSheet").showModal();
  });
  $("#profileForm").elements.upi_id.addEventListener("input", () => { $("#profileForm").elements.upi_ok.checked = false; });
  $("#profileForm").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const f = ev.target, body = {};
    ["owner_name", "shop_name", "city", "email", "upi_id", "gstin"].forEach((k) => { body[k] = f.elements[k].value.trim(); });
    body.gstin = body.gstin.replace(/[\s-]/g, "").toUpperCase();
    if (body.upi_id !== S.shop.upi_id && !f.elements.upi_ok.checked) { $("#profileErr").textContent = t("pe_upi_confirm"); return; }
    if (body.gstin && !gstinOk(body.gstin)) { $("#profileErr").textContent = t("pe_invalid_gstin"); return; }
    try {
      S.shop = await api("/api/me", { method: "PATCH", body: JSON.stringify(body) });
      $("#shop").textContent = S.shop.shop_name;
      renderProfile();
      $("#profileSheet").close(); toast(t("profile_saved")); refreshAll();
    } catch (e) { $("#profileErr").textContent = e.message; }
  });
  // light / dark: saved on this phone; "auto" follows the phone's own setting
  function applyTheme() {
    const t = store.get("kv_theme", "light");
    const dark = t === "dark" || (t === "auto" && window.matchMedia && matchMedia("(prefers-color-scheme: dark)").matches);
    document.documentElement.dataset.theme = dark ? "dark" : "light";
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.content = dark ? "#2a120c" : "#7a1f12";
  }
  $("#themeSel").value = store.get("kv_theme", "light");
  $("#themeSel").addEventListener("change", (ev) => { store.set("kv_theme", ev.target.value); applyTheme(); });
  if (window.matchMedia) matchMedia("(prefers-color-scheme: dark)").addEventListener?.("change", applyTheme);
  applyTheme();
  $("#sarvamMic").checked = store.get("kv_sarvam_mic", false);
  $("#sarvamMic").addEventListener("change", (ev) => { store.set("kv_sarvam_mic", ev.target.checked); renderEngine(); });
  $("#logoutBtn").addEventListener("click", async () => {
    if (!confirm(t("logout_q"))) return;
    try { await fetch("/api/auth/logout", { method: "POST" }); } catch { /* */ }
    location.replace("/login");
  });
  [["#handsFree", "handsFree", "bk_handsfree"], ["#alwaysOn", "always", "bk_always"], ["#speakOn", "speakOn", "bk_speak"],
   ["#showJson", "showJson", "bk_json"]].forEach(([sel, key, sk]) => {
    const el = $(sel); el.checked = S[key];
    el.addEventListener("change", () => {
      S[key] = el.checked; store.set(sk, el.checked); $("#debugBox").hidden = !S.showJson;
      if (key === "always" && !el.checked) pauseLoop();
    });
  });
  $("#askReceipt").addEventListener("change", async (ev) => {
    try { await api("/api/prefs", { method: "POST", body: JSON.stringify({ ask_receipt: ev.target.checked }) }); }
    catch (e) { toast(e.message); }
  });
  $("#resetDemo").addEventListener("click", async () => {
    if (!confirm(t("reset_q"))) return;
    try { await api("/api/demo/reset", { method: "POST" }); $("#chat").innerHTML = ""; renderCard(null); refreshAll(true); toast(t("reset_done")); $("#settingsSheet").close(); }
    catch (e) { toast(e.message); }
  });

  // ---------------------------------------------------------------- input wiring
  $("#mic").addEventListener("click", () => {
    if (S.speaking) { stopSpeaking(); return startListening(); }
    if (S.listening) {
      // hands-free already listening: a tap means "I want to say something" -- take the next sentence without
      // the name and keep listening. A second tap within 1.5 s stops it (it used to stop on the first tap, so a
      // shopkeeper tapping to speak switched the mic off and the sentence was lost)
      if (S.loop && Date.now() - (S.tapAt || 0) > 1500) {
        S.tapAt = Date.now();
        S.awake = ANSWER_WINDOW + 1; S.lastWake = Date.now(); keepSession(); showWake();
        setMic("listening"); toast(t("wake_yes"));
        return;
      }
      S.tapAt = 0; pauseLoop(); return stopListening();
    }
    S.tapAt = Date.now();
    if (S.always) {
      const first = !S.loop;
      S.loop = true; S.silent = 0; S.awake = ANSWER_WINDOW + 1; S.lastWake = Date.now();
      if (first && !S.wakeIntro) {                   // once: tell how hands-free works
        S.wakeIntro = true; tip("wake", "👂 " + t("wake_intro"));
      }
    }
    startListening();
  });
  $("#typeIn").addEventListener("focus", () => { if (S.loop || S.listening) { pauseLoop(); stopListening(); } });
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

  // ---------------------------------------------------------------- PIN lock
  let lastInput = Date.now(), hiddenAt = 0;
  const PIN = { mode: null, buf: "", first: "", current: "", next: null, busy: false };
  ["pointerdown", "keydown", "touchstart"].forEach((ev) => document.addEventListener(ev, () => { lastInput = Date.now(); }, { passive: true }));
  function pinDots() { $$("#pinDots i").forEach((d, i) => d.classList.toggle("on", i < PIN.buf.length)); }
  function pinShake(msg) {
    $("#pinMsg").textContent = msg || "";
    const d = $("#pinDots"); d.classList.remove("shake"); void d.offsetWidth; d.classList.add("shake");
    PIN.buf = ""; pinDots();
  }
  function pinOpen(mode, title, msg) {
    PIN.mode = mode; PIN.buf = "";
    $("#pinTitle").textContent = title; $("#pinMsg").textContent = msg || "";
    $("#pinCancel").style.visibility = mode === "unlock" ? "hidden" : "visible";
    $("#pinForgot").hidden = mode !== "unlock";
    $("#pinShop").textContent = (S.shop && S.shop.shop_name) || "";
    $("#pinLock").hidden = false; pinDots();
    if ($("#settingsSheet").open) $("#settingsSheet").close();
  }
  function pinClose() { $("#pinLock").hidden = true; PIN.mode = null; PIN.buf = ""; }
  async function pinPost(path, body) {
    const r = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
    let d = {}; try { d = await r.json(); } catch { /* */ }
    return { ok: r.ok, status: r.status, d };
  }
  function pinErr(d) {
    if (d.error === "pin_wrong") return t("pin_wrong", { n: d.tries_left });
    if (d.error === "pin_wait") return t("pin_wait", { s: d.wait_seconds });
    if (d.error === "pin_weak") return t("pin_weak");
    if (d.error === "pin_logout") { toast(t("pin_logout")); setTimeout(() => location.replace("/login"), 1500); return t("pin_logout"); }
    return d.error || "error";
  }
  let afterUnlock = null;
  function showLock() {
    if (PIN.mode === "unlock") return;
    pinOpen("unlock", t("pin_enter"));
  }
  async function pinSubmit(pin) {
    if (PIN.busy) return;
    PIN.busy = true;
    try {
      if (PIN.mode === "unlock") {
        const r = await pinPost("/api/pin/unlock", { pin });
        if (r.ok) { pinClose(); lastInput = Date.now(); if (afterUnlock) { const f = afterUnlock; afterUnlock = null; f(); } else refreshAll(); }
        else pinShake(pinErr(r.d));
      } else if (PIN.mode === "current") {
        PIN.current = pin;
        if (PIN.next === "remove") {
          const r = await pinPost("/api/pin/remove", { pin });
          if (r.ok) { pinClose(); toast(t("pin_removed")); S.pin = { ...S.pin, has_pin: false }; }
          else pinShake(pinErr(r.d));
        } else { pinOpen("set1", t("pin_new")); }
      } else if (PIN.mode === "set1") {
        PIN.first = pin; pinOpen("set2", t("pin_again"));
      } else if (PIN.mode === "set2") {
        if (pin !== PIN.first) { pinOpen("set1", t("pin_new"), t("pin_mismatch")); return; }
        const r = await pinPost("/api/pin/set", { new_pin: pin, pin: PIN.current });
        if (r.ok) { pinClose(); toast(t("pin_saved")); S.pin = { ...(S.pin || {}), has_pin: true, locked: false }; lastInput = Date.now(); }
        else if (r.d.error === "pin_weak" || r.d.error === "pin_format") pinOpen("set1", t("pin_new"), t("pin_weak"));
        else { const m = pinErr(r.d); pinOpen(S.pin && S.pin.has_pin ? "current" : "set1", S.pin && S.pin.has_pin ? t("pin_current") : t("pin_new"), m); }
      }
    } finally { PIN.busy = false; }
  }
  $("#pinPad").addEventListener("click", (ev) => {
    const b = ev.target.closest("button"); if (!b || !PIN.mode) return;
    if (b.dataset.k === "back") { PIN.buf = PIN.buf.slice(0, -1); return pinDots(); }
    if (b.dataset.k === "cancel") return pinClose();
    if (PIN.buf.length >= 4) return;
    PIN.buf += b.textContent.trim(); pinDots();
    if (PIN.buf.length === 4) setTimeout(() => pinSubmit(PIN.buf), 120);
  });
  document.addEventListener("keydown", (e) => {
    if (!PIN.mode) return;
    if (/^\d$/.test(e.key) && PIN.buf.length < 4) { PIN.buf += e.key; pinDots(); if (PIN.buf.length === 4) setTimeout(() => pinSubmit(PIN.buf), 120); }
    else if (e.key === "Backspace") { PIN.buf = PIN.buf.slice(0, -1); pinDots(); }
    else if (e.key === "Escape" && PIN.mode !== "unlock") pinClose();
    e.stopPropagation();
  }, true);
  $("#pinForgot").addEventListener("click", async () => {
    if (!confirm(t("pin_forgot_q"))) return;
    try { await fetch("/api/auth/logout", { method: "POST" }); } catch { /* */ }
    location.replace("/login");
  });
  async function refreshPinState() {
    try { S.pin = await api("/api/pin/status"); } catch { return; }
    const p = S.pin;
    $("#pinState").textContent = p.has_pin ? t("s2_on") : t("s2_off");
    $("#pinIdleBox").hidden = !p.has_pin;
    $("#pinIdle").value = String(p.idle_minutes || 0);
    $("#pinSet").hidden = p.has_pin; $("#pinChange").hidden = !p.has_pin; $("#pinRemove").hidden = !p.has_pin; $("#pinLockNow").hidden = !p.has_pin;
  }
  $("#pinSet").addEventListener("click", () => { PIN.current = ""; pinOpen("set1", t("pin_new")); });
  $("#pinChange").addEventListener("click", () => {
    PIN.next = "change";
    if (S.pin && S.pin.can_reset) { PIN.current = ""; pinOpen("set1", t("pin_new")); } else pinOpen("current", t("pin_current"));
  });
  $("#pinRemove").addEventListener("click", () => { PIN.next = "remove"; pinOpen("current", t("pin_current")); });
  $("#pinLockNow").addEventListener("click", async () => { await pinPost("/api/pin/lock"); showLock(); });
  $("#pinIdle").addEventListener("change", async (ev) => {
    const r = await pinPost("/api/pin/idle", { minutes: +ev.target.value });
    if (r.ok) { S.pin.idle_minutes = r.d.idle_minutes; refreshPinState(); toast("✓"); } else toast(pinErr(r.d));
  });
  $("#shutOpen").addEventListener("click", () => { $("#shopShut").hidden = true; refreshAll(); toast(t("shut_opened")); });
  let closingNow = false;
  async function closeShop() {
    if (closingNow) return;        // the voice "okay" and a tap together still close once
    closingNow = true;
    pauseLoop(); stopListening();   // the mic must not open again while the shop is closing
    // "dukaan band" -> okay: with a PIN the app locks; without one this phone is logged out (OTP tomorrow)
    let r = null;
    try { r = await pinPost("/api/shop/close"); } catch { /* offline */ }
    if (r && r.status === 423) { closingNow = false; showLock(); return; }      // already locked
    if (!r || !r.ok) {                                                           // not closed: say so, stay open
      closingNow = false; toast(t("close_failed")); return;
    }
    // let "दुकान बंद। आज का हिसाब सेव है। कल मिलते हैं" finish before the lock or the login page
    const started = Date.now();
    await new Promise((res) => setTimeout(res, 600));             // speech starts just after this action
    while (S.speaking && Date.now() - started < 60000) await new Promise((res) => setTimeout(res, 200));
    await new Promise((res) => setTimeout(res, Math.max(400, 1800 - (Date.now() - started))));
    closingNow = false;
    if (r.d.result === "locked") showLock();
    else if (r.d.result === "closed_demo") $("#shopShut").hidden = false;
    else location.replace("/login");
  }
  const idleMs = () => (S.pin && S.pin.idle_minutes ? S.pin.idle_minutes * 60000 : 0);
  async function lockIfIdle() {
    if (!S.pin || !S.pin.has_pin || PIN.mode || !idleMs()) return;
    if (Date.now() - lastInput > idleMs()) { await pinPost("/api/pin/lock"); showLock(); }
  }
  setInterval(lockIfIdle, 15000);
  document.addEventListener("visibilitychange", async () => {
    if (document.hidden) { hiddenAt = Date.now(); return; }
    if (!S.pin || !S.pin.has_pin) return;
    if (hiddenAt && idleMs() && Date.now() - hiddenAt > idleMs()) { await pinPost("/api/pin/lock"); showLock(); }
    else { try { S.pin = await api("/api/pin/status"); if (S.pin.locked) showLock(); } catch { /* */ } }
  });

  // ---------------------------------------------------------------- install as an app
  if ("serviceWorker" in navigator) {
    window.addEventListener("load", () => { navigator.serviceWorker.register("/sw.js").catch(() => {}); });
  }
  let installEvt = null;
  const standalone = () => window.matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;
  function renderInstall() {
    const ios = /iphone|ipad|ipod/i.test(navigator.userAgent);
    $("#installBtn").hidden = !installEvt || standalone();
    $("#installNote").textContent = standalone() ? t("install_done") : installEvt ? "" : ios ? t("install_ios") : t("install_other");
    $("#installGroup").hidden = standalone();     // already an app on the home screen: nothing to say
  }
  window.addEventListener("beforeinstallprompt", (e) => { e.preventDefault(); installEvt = e; renderInstall(); });
  window.addEventListener("appinstalled", () => { installEvt = null; renderInstall(); toast(t("install_done")); });
  $("#installBtn").addEventListener("click", async () => {
    if (!installEvt) return;
    installEvt.prompt();
    try { await installEvt.userChoice; } catch { /* */ }
    installEvt = null; renderInstall();
  });
  function launchAction() {
    // home-screen shortcuts: long-press the icon -> "Bolo" opens with the mic, "Dukaan band" closes the day
    const q = new URLSearchParams(location.search);
    if (q.has("mic") || q.has("close")) history.replaceState(null, "", "/");
    if (q.get("close") === "1") return send("dukaan band", { typed: true, button: true });
    if (q.get("mic") === "1") {
      $("#mic").classList.add("pulse-hint");
      try { startListening(); } catch { toast(t("mic_tap")); }
    }
  }

  // ---------------------------------------------------------------- boot
  (async function init() {
    $("#debugBox").hidden = !S.showJson;
    loadVoices();
    applyI18n();
    renderOffline();
    if (offQ().length && navigator.onLine !== false) setTimeout(offlineNext, 3500);   // lines saved while offline
    if (navigator.onLine === false) {           // opened with no internet: the last known numbers and shop name
      const last = store.get("kv_last_sum", null), shopName = store.get("kv_last_shop", "");
      if (last) { S.sum = last; renderSummary(); }
      if (shopName) $("#shop").textContent = shopName;
    }
    try {
      const [h, me] = await Promise.all([api("/api/health"), api("/api/me")]);
      S.features = h.features || {};
      S.shop = me;
      $("#shop").textContent = me.shop_name;
      store.set("kv_last_shop", me.shop_name);
      renderProfile();
      if (!h.demo_mode || !me.is_demo) $("#resetDemo").hidden = true;   // only the demo shop can be reset
      // the shop's saved language decides: this phone may still hold another shop's choice
      // (not for the shared demo shop: every visitor picks their own language there)
      if (me.lang && me.lang !== S.lang && !me.is_demo) { S.lang = me.lang; store.set("bk_lang", me.lang); applyI18n(); }
    } catch (e) { if (e.message !== "login required") toast(t("no_connect")); }
    renderEngine();
    try { S.pin = await api("/api/pin/status"); } catch { /* */ }
    if (S.pin && S.pin.locked) {
      afterUnlock = () => { refreshAll(); launchAction(); };
      showLock();
    } else {
      refreshAll();
      setTimeout(launchAction, 300);
    }
    if (!S.lang) return openLangPicker(true);   // first visit: the shopkeeper picks a language before anything else
    try { const w = await api(`/api/welcome?lang=${S.lang}`); addMsg("bot", w.text, { reply: w, greet: true }); } catch { /* */ }
  })();
})();
