/* Khata Vaani login: mobile -> OTP -> (new shop) shop details. The server re-checks every field. */
(() => {
  "use strict";
  const $ = (s) => document.querySelector(s);
  const LANGS = (window.BK_LANGS || []).filter((l) => l.ready);

  const TXT = {
    hi: {
      tagline: "बोलकर उधार लिखें", s_phone: "मोबाइल", s_otp: "OTP", s_setup: "दुकान",
      phone_h: "अपने मोबाइल नंबर से शुरू करें",
      phone_sub: "हम इस नंबर पर एक OTP भेजेंगे। पुरानी दुकान हो तो सीधे लॉग इन, नई हो तो दुकान जोड़ें।",
      mobile: "मोबाइल नंबर", send_otp: "OTP भेजें", or: "या", demo: "डेमो दुकान देखें (बिना OTP)",
      demo_sub: "जजों और जाँच के लिए: पहले से भरे ग्राहकों वाली नमूना दुकान।",
      privacy: "आपका नंबर सिर्फ़ लॉग इन के लिए है। हम इसे किसी को नहीं देते।",
      otp_h: "OTP डालें", otp_sent: "6 अंकों का OTP भेजा गया", change: "नंबर बदलें", otp: "OTP",
      verify: "जाँचें और आगे बढ़ें", resend_in: "{s} सेकंड में फिर भेज सकते हैं", resend: "OTP फिर भेजें",
      demo_otp: "डेमो मोड: SMS नहीं जाता। आपका OTP है", fill: "भरें",
      setup_h: "अपनी दुकान जोड़ें", setup_sub: "नंबर जाँच लिया गया:", star_note: "* वाले सभी ज़रूरी हैं।",
      owner: "आपका नाम", owner_ph: "जैसे सुनील पासवान", shop: "दुकान का नाम", shop_ph: "जैसे सुनील जनरल स्टोर",
      lang: "ऐप की भाषा", lang_sub: "ऐप इसी भाषा में सुनेगा, बोलेगा और लिखेगा। बाद में बदल सकते हैं।",
      city: "शहर / इलाका", city_ph: "जैसे कंकड़बाग, पटना", email: "ईमेल", optional: "(ज़रूरी नहीं)",
      upi: "UPI ID (पैसे लेने के लिए)", upi_ph: "जैसे 98765xxxxx@ybl या name@okicici",
      upi_hint: "PhonePe, Google Pay, Paytm या BHIM में \"मेरा UPI ID\" में मिलेगा।",
      qr_empty: "UPI ID डालते ही यहाँ आपका QR बनेगा",
      qr_note: "अपने फ़ोन के UPI ऐप से यह QR स्कैन करें: वहाँ आपका नाम दिखे तो UPI ID सही है।",
      upi_confirm: "यह UPI ID मेरी है, और मैंने QR स्कैन करके जाँच लिया है।",
      starter: "20 आम सामान की तैयार लिस्ट से शुरू करें (टाटा नमक, मैगी, पारले-जी, चीनी…)। बाद में स्टॉक में बदल सकते हैं।",
      terms: "मुझे मंज़ूर है: ग्राहकों का हिसाब इस दुकान के खाते में सेव होगा, और रिमाइंडर कभी अपने-आप नहीं जाएँगे।",
      start: "दुकान शुरू करें", beta: "बीटा", sending: "भेज रहे हैं…", checking: "जाँच रहे हैं…", saving: "सेव कर रहे हैं…",
      e_required: "यह भरना ज़रूरी है।", e_invalid_mobile: "10 अंकों का सही मोबाइल नंबर डालें (6, 7, 8 या 9 से शुरू)।",
      e_demo_number: "यह डेमो दुकान का नंबर है। अपना नंबर डालें या \"डेमो दुकान देखें\" दबाएँ।",
      e_invalid_otp_format: "OTP में 6 अंक होते हैं।", e_wrong_otp: "OTP गलत है। {n} कोशिश बाकी।",
      e_otp_expired: "OTP की समय-सीमा खत्म हो गई। नया OTP भेजें।",
      e_too_many_attempts: "बहुत बार गलत OTP। नया OTP भेजें।", e_too_soon: "{s} सेकंड रुककर फिर भेजें।",
      e_too_many: "बहुत बार कोशिश हुई। कुछ देर बाद फिर कोशिश करें।",
      e_invalid_name: "सिर्फ़ अक्षर लिखें (कम से कम 2), अंक या चिह्न नहीं।",
      e_invalid_shop: "दुकान का सही नाम लिखें (कम से कम 2 अक्षर)।", e_invalid_lang: "एक भाषा चुनें।",
      e_invalid_email: "ईमेल सही नहीं लग रहा, जैसे name@example.com। या खाली छोड़ दें।",
      e_invalid_upi: "UPI ID ऐसा होता है: नाम या नंबर, फिर @, फिर बैंक, जैसे 9876543210@ybl",
      e_invalid_city: "शहर/इलाके में सिर्फ़ अक्षर लिखें, या खाली छोड़ दें।",
      e_signup_expired: "समय निकल गया। फिर से मोबाइल नंबर से शुरू करें।", e_already_registered: "यह नंबर पहले से जुड़ा है। लॉग इन करें।",
      e_network: "सर्वर से जुड़ नहीं पाए। इंटरनेट जाँचें और फिर कोशिश करें।", e_fix: "ऊपर लाल लिखे खाने ठीक करें।",
      e_bad_token: "OTP की जाँच नहीं हो पाई। फिर कोशिश करें।", e_firebase: "SMS नहीं जा पाया: {m}",
      e_other_device: "इस नंबर से दुकान पहले से बनी है। डेमो OTP मोड में यह दुकान सिर्फ़ उसी फ़ोन से खुलती है जिससे बनी थी। उस फ़ोन पर प्रोफ़ाइल → 'दूसरे डिवाइस पर खोलें' दबाकर कोड लीजिए।",
      e_link_wrong: "कोड गलत है। {n} कोशिश बाकी।", link_have: "मेरे पास दूसरे डिवाइस का कोड है", link_h: "दूसरे डिवाइस का कोड डालें",
      link_sub: "लॉग इन वाले फ़ोन पर: प्रोफ़ाइल → 'दूसरे डिवाइस पर खोलें'। दुकान का नंबर:",
      e_link_expired: "कोड खत्म हो गया या गलत नंबर। लॉग इन वाले फ़ोन पर नया कोड बनाइए।",
    },
    en: {
      tagline: "Write udhaar by speaking", s_phone: "Mobile", s_otp: "OTP", s_setup: "Shop",
      phone_h: "Start with your mobile number",
      phone_sub: "We will send an OTP to this number. Existing shops log straight in; new shops add their details.",
      mobile: "Mobile number", send_otp: "Send OTP", or: "or", demo: "Try the demo shop (no OTP)",
      demo_sub: "For judges and testing: a sample shop with customers already added.",
      privacy: "Your number is only used to log in. We never share it.",
      otp_h: "Enter the OTP", otp_sent: "6-digit OTP sent to", change: "Change number", otp: "OTP",
      verify: "Verify and continue", resend_in: "You can resend in {s} s", resend: "Resend OTP",
      demo_otp: "Demo mode: no SMS is sent. Your OTP is", fill: "Fill in",
      setup_h: "Add your shop", setup_sub: "Number verified:", star_note: "Everything marked * is required.",
      owner: "Your name", owner_ph: "e.g. Sunil Paswan", shop: "Shop name", shop_ph: "e.g. Sunil General Store",
      lang: "App language", lang_sub: "The app will listen, speak and write in this language. You can change it later.",
      city: "City / area", city_ph: "e.g. Kankarbagh, Patna", email: "Email", optional: "(optional)",
      upi: "UPI ID (to receive payments)", upi_ph: "e.g. 98765xxxxx@ybl or name@okicici",
      upi_hint: "Find it under \"My UPI ID\" in PhonePe, Google Pay, Paytm or BHIM.",
      qr_empty: "Your QR appears here as you type your UPI ID",
      qr_note: "Scan this QR with your own UPI app: if it shows your name, the UPI ID is right.",
      upi_confirm: "This UPI ID is mine, and I checked it by scanning the QR.",
      starter: "Start with a ready list of 20 common items (Tata Salt, Maggi, Parle-G, Cheeni…). You can change it later in Stock.",
      terms: "I agree: customer accounts are saved in this shop's account, and reminders are never sent automatically.",
      start: "Start my shop", beta: "beta", sending: "Sending…", checking: "Checking…", saving: "Saving…",
      e_required: "This is required.", e_invalid_mobile: "Enter a valid 10-digit mobile number (starting 6, 7, 8 or 9).",
      e_demo_number: "That is the demo shop's number. Enter your own, or tap \"Try the demo shop\".",
      e_invalid_otp_format: "The OTP has 6 digits.", e_wrong_otp: "Wrong OTP. {n} tries left.",
      e_otp_expired: "This OTP has expired. Send a new one.",
      e_too_many_attempts: "Too many wrong tries. Send a new OTP.", e_too_soon: "Wait {s} s before sending again.",
      e_too_many: "Too many tries. Please try again later.",
      e_invalid_name: "Use letters only (at least 2), no digits or symbols.",
      e_invalid_shop: "Enter your shop's name (at least 2 letters).", e_invalid_lang: "Pick a language.",
      e_invalid_email: "That doesn't look like an email, e.g. name@example.com. Or leave it empty.",
      e_invalid_upi: "A UPI ID looks like name or number, then @, then the bank, e.g. 9876543210@ybl",
      e_invalid_city: "Use letters only for the city or area, or leave it empty.",
      e_signup_expired: "Time ran out. Start again with your mobile number.", e_already_registered: "This number already has a shop. Log in instead.",
      e_network: "Could not reach the server. Check the internet and try again.", e_fix: "Fix the fields marked in red above.",
      e_bad_token: "The OTP could not be verified. Please try again.", e_firebase: "Could not send the SMS: {m}",
      e_other_device: "This number already has a shop. In demo-OTP mode it opens only on the device that created it. On that device, open Profile → 'Open on another device' to get a code.",
      e_link_wrong: "Wrong code. {n} tries left.", link_have: "I have a code from my other device", link_h: "Enter the code from your other device",
      link_sub: "On your logged-in phone: Profile → 'Open on another device'. Shop number:",
      e_link_expired: "The code has expired, or the number is wrong. Make a new code on your logged-in phone.",
    },
  };
  // The login page is in English for everyone; the shopkeeper picks the app's language during shop setup.
  let ui = "en";
  Object.assign(TXT.hi, { gst_q: "क्या दुकान GST में रजिस्टर्ड है?", gst_no: "नहीं", gst_yes: "हाँ", gstin: "GST नंबर (15 अक्षर)",
    gstin_hint: "यह नंबर आपके हर बिल (इनवॉइस) पर छपेगा।",
    e_invalid_gstin: "GST नंबर सही नहीं लगता। 15 अक्षर ध्यान से दोबारा देखें, जैसे 22AAAAA0000A1Z5" });
  Object.assign(TXT.en, { gst_q: "Is the shop registered under GST?", gst_no: "No", gst_yes: "Yes", gstin: "GST number (15 characters)",
    gstin_hint: "It will be printed on every invoice.",
    e_invalid_gstin: "That GST number doesn't look right. Check all 15 characters, e.g. 22AAAAA0000A1Z5" });
  const t = (k, vars) => { let v = (TXT[ui] || TXT.hi)[k] ?? TXT.hi[k] ?? k;
    if (vars) for (const [a, b] of Object.entries(vars)) v = v.replace("{" + a + "}", b); return v; };

  const S = { cfg: null, mobile: null, signup: null, lang: null, resendT: null, fb: null, confirm: null };

  // ------------------------------------------------------------- the same rules as app/accounts.py
  const V = {
    mobile(raw) {
      let d = (raw || "").replace(/\D/g, "");
      if (d.length === 12 && d.startsWith("91")) d = d.slice(2); else if (d.length === 11 && d.startsWith("0")) d = d.slice(1);
      if (!/^[6-9]\d{9}$/.test(d) || new Set(d).size === 1) return [null, "invalid_mobile"];
      if (d === "9000000000") return [null, "demo_number"];
      return [d, null];
    },
    nameLike(v, min, max, extra, digits) {
      if (v.length < min || v.length > max) return false;
      let letters = 0;
      for (const ch of v) {
        if (/\p{L}/u.test(ch)) letters++;
        else if (/\p{M}/u.test(ch) || extra.includes(ch) || (digits && /\p{Nd}/u.test(ch))) continue;
        else return false;
      }
      return letters >= 2;
    },
    clean: (v) => (v || "").normalize("NFC").replace(/\s+/g, " ").trim(),
    owner_name(v) { v = V.clean(v); return !v ? "required" : V.nameLike(v, 2, 50, " .'-", false) ? null : "invalid_name"; },
    shop_name(v) { v = V.clean(v); return !v ? "required" : V.nameLike(v, 2, 60, " .'-&/(),#", true) ? null : "invalid_shop"; },
    city(v) { v = V.clean(v); return !v || V.nameLike(v, 2, 60, " .,'-", false) ? null : "invalid_city"; },
    email(v) { v = (v || "").trim(); if (!v) return null;
      return v.length <= 254 && !v.includes("..") && /^[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}$/.test(v) ? null : "invalid_email"; },
    upi_id(v) { v = (v || "").trim(); return !v ? "required" : /^[A-Za-z0-9][A-Za-z0-9._\-]{1,255}@[A-Za-z][A-Za-z0-9]{1,63}$/.test(v) ? null : "invalid_upi"; },
    // GST number: format and the official check character (catches a single mistyped character)
    gstin(v) {
      if (!gstReg()) return null;
      v = (v || "").replace(/[\s-]/g, "").toUpperCase();
      if (!v) return "required";
      const C = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ";
      if (!/^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$/.test(v)) return "invalid_gstin";
      const st = +v.slice(0, 2);
      if (!((st >= 1 && st <= 38) || st === 97 || st === 99)) return "invalid_gstin";
      let sum = 0;
      for (let i = 0; i < 14; i++) { const p = C.indexOf(v[i]) * (i % 2 ? 2 : 1); sum += Math.floor(p / 36) + (p % 36); }
      return C[(36 - (sum % 36)) % 36] === v[14] ? null : "invalid_gstin";
    },
  };
  function gstReg() { const r = document.querySelector('input[name="gst_reg"]:checked'); return !!r && r.value === "yes"; }

  // ------------------------------------------------------------- helpers
  let toastT;
  function toast(msg) { const el = $("#toast"); el.textContent = msg; el.classList.add("show");
    clearTimeout(toastT); toastT = setTimeout(() => el.classList.remove("show"), 3500); }
  async function api(path, body) {
    let r;
    try { r = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) }); }
    catch { const e = new Error("network"); e.code = "network"; throw e; }
    let data = {}; try { data = await r.json(); } catch { /* */ }
    if (!r.ok) { const e = new Error(data.error || "error"); e.code = data.error || "network"; e.data = data; e.status = r.status; throw e; }
    return data;
  }
  function errText(e) {
    const d = e.data || {};
    if (e.code === "wrong_otp") return t(S.link ? "e_link_wrong" : "e_wrong_otp", { n: d.attempts_left });
    if (e.code === "too_soon") return t("e_too_soon", { s: d.retry_after });
    const k = "e_" + e.code; return TXT.hi[k] ? t(k) : t("e_network");
  }
  function setErr(field, code) {
    const el = document.querySelector(`[data-err="${field}"]`) || $("#" + field + "Err");
    const input = $("#" + field);
    if (el) el.textContent = code ? t("e_" + code) : "";
    if (!code && !document.querySelector('[aria-invalid="true"]')) { const se = $("#setupErr"); if (se) se.textContent = ""; }
    if (input && input.type !== "checkbox") { input.setAttribute("aria-invalid", code ? "true" : "false"); input.classList.toggle("ok", !code && !!input.value.trim()); }
  }
  function busy(btn, on, label) {
    btn.disabled = on;
    if (on) { btn.dataset.label = btn.textContent; btn.textContent = label; } else if (btn.dataset.label) btn.textContent = btn.dataset.label;
  }
  function show(step) {
    ["phone", "otp", "setup"].forEach((s, i, all) => {
      $(`#${s}Screen`).hidden = s !== step;
      const li = document.querySelector(`.steps [data-step="${s}"]`);
      li.classList.toggle("on", s === step);
      li.classList.toggle("done", all.indexOf(s) < all.indexOf(step));
    });
    const first = $(`#${step}Screen input`); if (first) setTimeout(() => first.focus(), 50);
  }
  function applyUi() {
    document.documentElement.lang = ui;
    document.querySelectorAll("[data-t]").forEach((el) => { el.textContent = t(el.dataset.t); });
    document.querySelectorAll("[data-tph]").forEach((el) => { el.placeholder = t(el.dataset.tph); });
    document.querySelectorAll(".ui-lang button").forEach((b) => b.classList.toggle("on", b.dataset.ui === ui));
    renderLangs(); tickResend();
  }
  function goApp(shop) {
    // the shared demo shop's saved language belongs to whoever tried it last: a visitor keeps their own choice,
    // and a first-time visitor gets the language picker; a real shop opens in its own language
    if (!shop.is_demo) {
      try { localStorage.setItem("bk_lang", JSON.stringify(shop.lang)); } catch { /* */ }
    } else {
      // the demo opens straight into the app in the language this page is in (🌐 in the app changes it)
      try { if (!localStorage.getItem("bk_lang")) localStorage.setItem("bk_lang", JSON.stringify(ui)); } catch { /* */ }
    }
    location.replace("/");
  }

  // ------------------------------------------------------------- 1. mobile
  $("#mobile").addEventListener("input", () => { setErr("mobile", null); });
  $("#mobile").addEventListener("blur", () => { const v = $("#mobile").value; if (v) setErr("mobile", V.mobile(v)[1]); });
  $("#phoneForm").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const [m, err] = V.mobile($("#mobile").value);
    if (err) { setErr("mobile", err); $("#mobile").focus(); return; }
    S.mobile = m;
    await sendOtp($("#sendBtn"));
  });
  async function sendOtp(btn) {
    busy(btn, true, t("sending"));
    try {
      if (S.cfg.otp_mode === "firebase") await firebaseSend();
      else {
        const r = await api("/api/auth/otp/send", { mobile: S.mobile });
        showDemoOtp(r.demo_otp);
      }
      $("#otpTo").textContent = "+91 " + S.mobile.slice(0, 5) + " " + S.mobile.slice(5);
      $("#otp").value = ""; setErr("otp", null);
      startResend(S.cfg.resend_after || 30);
      show("otp");
    } catch (e) {
      if ($("#phoneScreen").hidden) $("#otpErr").textContent = e.firebase || errText(e);
      else { $("#mobileErr").textContent = e.firebase || errText(e); }
      $("#linkBtn").hidden = e.code !== "other_device";
      if (e.code === "too_soon") startResend(e.data.retry_after);
    } finally { busy(btn, false); }
  }
  function showDemoOtp(code) {
    const box = $("#demoOtp");
    if (!code) { box.hidden = true; return; }
    box.hidden = false;
    box.innerHTML = `${t("demo_otp")} <b>${code}</b> <button class="link" type="button" id="fillOtp">${t("fill")}</button>`;
    $("#fillOtp").addEventListener("click", () => { $("#otp").value = code; $("#otp").focus(); });
  }
  let resendLeft = 0;
  function startResend(s) {
    resendLeft = s; clearInterval(S.resendT); tickResend();
    S.resendT = setInterval(() => { resendLeft--; tickResend(); if (resendLeft <= 0) clearInterval(S.resendT); }, 1000);
  }
  function tickResend() {
    const b = $("#resendBtn"); if (!b) return;
    b.disabled = resendLeft > 0;
    b.textContent = resendLeft > 0 ? t("resend_in", { s: resendLeft }) : t("resend");
  }
  $("#resendBtn").addEventListener("click", () => sendOtp($("#resendBtn")));
  $("#changeNum").addEventListener("click", () => { $("#demoOtp").hidden = true; linkMode(false); show("phone"); });
  $("#mobile").addEventListener("input", () => { $("#linkBtn").hidden = true; });

  // Open on another device: the code comes from a phone where this shop is already logged in
  function linkMode(on) {
    S.link = on;
    $("#otpScreen h2").textContent = on ? t("link_h") : t("otp_h");
    $("#otpScreen [data-t='otp_sent']").textContent = on ? t("link_sub") : t("otp_sent");
    $("#resendBtn").hidden = on;
    if (on) $("#demoOtp").hidden = true;
  }
  $("#linkBtn").addEventListener("click", () => {
    linkMode(true);
    $("#otpTo").textContent = "+91 " + S.mobile.slice(0, 5) + " " + S.mobile.slice(5);
    $("#otp").value = ""; setErr("otp", null);
    show("otp");
  });

  // ------------------------------------------------------------- 2. OTP
  $("#otp").addEventListener("input", () => {
    $("#otp").value = $("#otp").value.replace(/\D/g, "").slice(0, 6); setErr("otp", null);
    if ($("#otp").value.length === 6) $("#otpForm").requestSubmit();     // auto-verify when 6 digits are in
  });
  $("#otpForm").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const code = $("#otp").value.trim();
    if (!/^\d{6}$/.test(code)) { setErr("otp", "invalid_otp_format"); return; }
    const btn = $("#verifyBtn");
    busy(btn, true, t("checking"));
    try {
      const r = S.link ? await api("/api/auth/link/verify", { mobile: S.mobile, code })
        : S.cfg.otp_mode === "firebase" ? await firebaseVerify(code) : await api("/api/auth/otp/verify", { mobile: S.mobile, otp: code });
      if (r.status === "logged_in") return goApp(r.shop);
      S.signup = r.signup_token;
      $("#setupMobile").textContent = "+91 " + S.mobile.slice(0, 5) + " " + S.mobile.slice(5);
      show("setup");
    } catch (e) {
      $("#otpErr").textContent = e.firebase || errText(e);
      $("#otp").setAttribute("aria-invalid", "true"); $("#otp").select();
    } finally { busy(btn, false); }
  });

  // ------------------------------------------------------------- Firebase phone OTP (when configured)
  function loadScript(src) {
    return new Promise((res, rej) => { const s = document.createElement("script"); s.src = src; s.onload = res; s.onerror = rej; document.head.appendChild(s); });
  }
  async function firebaseReady() {
    if (S.fb) return S.fb;
    await loadScript("https://www.gstatic.com/firebasejs/10.12.2/firebase-app-compat.js");
    await loadScript("https://www.gstatic.com/firebasejs/10.12.2/firebase-auth-compat.js");
    firebase.initializeApp(S.cfg.firebase);
    S.fb = firebase.auth();
    S.fb.languageCode = ui === "en" ? "en" : "hi";
    return S.fb;
  }
  async function firebaseSend() {
    try {
      const auth = await firebaseReady();
      if (!window.kvRecaptcha) window.kvRecaptcha = new firebase.auth.RecaptchaVerifier("recaptcha", { size: "invisible" });
      S.confirm = await auth.signInWithPhoneNumber("+91" + S.mobile, window.kvRecaptcha);
    } catch (e) {
      const err = new Error("firebase"); err.code = e.code === "auth/too-many-requests" ? "too_many" : "firebase";
      err.firebase = err.code === "too_many" ? t("e_too_many") : t("e_firebase", { m: e.message || e.code }); throw err;
    }
  }
  async function firebaseVerify(code) {
    let idToken;
    try { const cred = await S.confirm.confirm(code); idToken = await cred.user.getIdToken(); }
    catch (e) {
      const err = new Error("firebase");
      err.code = e.code === "auth/invalid-verification-code" ? "wrong_otp" : e.code === "auth/code-expired" ? "otp_expired" : "bad_token";
      err.firebase = err.code === "wrong_otp" ? t("e_wrong_otp", { n: "" }).replace(/ \S* ?$/, "") : t("e_" + err.code);
      throw err;
    }
    return api("/api/auth/firebase", { id_token: idToken });
  }

  // ------------------------------------------------------------- 3. shop details
  function renderLangs() {
    $("#langGrid").innerHTML = LANGS.map((L) => `<button type="button" class="lang-card" role="radio" data-code="${L.code}"
      aria-checked="${L.code === S.lang}"><b>${L.native}</b><small>${L.english}${L.beta ? ` <span class="beta">${t("beta")}</span>` : ""}</small></button>`).join("");
    $("#langGrid").querySelectorAll("[data-code]").forEach((b) => b.addEventListener("click", () => {
      S.lang = b.dataset.code; renderLangs(); setErr("lang", null);
    }));
  }
  const fields = ["owner_name", "shop_name", "city", "email", "upi_id", "gstin"];
  document.querySelectorAll('input[name="gst_reg"]').forEach((r) => r.addEventListener("change", () => {
    $("#gstinBox").hidden = !gstReg(); setErr("gstin", null);
    if (gstReg()) $("#gstin").focus();
  }));
  $("#gstin").addEventListener("input", () => { const el = $("#gstin"); el.value = el.value.toUpperCase().replace(/[^0-9A-Z]/g, ""); });
  fields.forEach((f) => {
    $("#" + f).addEventListener("blur", () => { const v = $("#" + f).value; if (v || (f !== "city" && f !== "gstin")) setErr(f, v ? V[f](v) : null); });
    $("#" + f).addEventListener("input", () => { if ($("#" + f).getAttribute("aria-invalid") === "true") setErr(f, V[f]($("#" + f).value)); });
  });
  ["upi_confirmed", "accept_terms"].forEach((f) => $("#" + f).addEventListener("change", () => setErr(f, null)));

  let qrT;
  function refreshQr() {
    clearTimeout(qrT);
    qrT = setTimeout(() => {
      const upi = $("#upi_id").value.trim(), img = $("#qrImg");
      const ok = upi && !V.upi_id(upi);
      $("#qrPreview .qr-empty").hidden = ok; img.hidden = !ok; $("#qrNote").hidden = !ok;
      if (ok) {
        img.src = `/api/auth/upi-qr.png?upi=${encodeURIComponent(upi)}&name=${encodeURIComponent(V.clean($("#shop_name").value) || "Shop")}`;
        img.alt = "UPI QR " + upi;
      }
      $("#upi_confirmed").checked = false;       // a changed UPI ID must be checked again
    }, 450);
  }
  $("#upi_id").addEventListener("input", refreshQr);
  $("#shop_name").addEventListener("change", () => { if (!$("#qrImg").hidden) refreshQr(); });

  $("#setupForm").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const data = Object.fromEntries(fields.map((f) => [f, $("#" + f).value]));
    data.lang = S.lang || "";
    data.upi_confirmed = $("#upi_confirmed").checked;
    data.accept_terms = $("#accept_terms").checked;
    data.starter_items = $("#starter_items").checked;
    data.gstin = gstReg() ? data.gstin.replace(/[\s-]/g, "").toUpperCase() : "";
    const errs = {};
    fields.forEach((f) => { const e = V[f](data[f]); if (e) errs[f] = e; });
    if (!data.lang) errs.lang = "required";
    if (!data.upi_confirmed) errs.upi_confirmed = "required";
    if (!data.accept_terms) errs.accept_terms = "required";
    [...fields, "lang", "upi_confirmed", "accept_terms"].forEach((f) => setErr(f, errs[f] || null));
    $("#setupErr").textContent = "";
    if (Object.keys(errs).length) {
      $("#setupErr").textContent = t("e_fix");
      const first = [...fields, "lang", "upi_confirmed", "accept_terms"].find((f) => errs[f]);
      (first === "lang" ? $("#langGrid") : $("#" + first)).scrollIntoView({ behavior: "smooth", block: "center" });
      return;
    }
    const btn = $("#setupBtn");
    busy(btn, true, t("saving"));
    try {
      const r = await api("/api/auth/signup", { signup_token: S.signup, ...data });
      goApp(r.shop);
    } catch (e) {
      if (e.code === "invalid" && e.data.errors) { Object.entries(e.data.errors).forEach(([f, c]) => setErr(f, c)); $("#setupErr").textContent = t("e_fix"); }
      else {
        $("#setupErr").textContent = errText(e);
        if (e.code === "signup_expired" || e.code === "already_registered") setTimeout(() => show("phone"), 2500);
      }
    } finally { busy(btn, false); }
  });

  // ------------------------------------------------------------- demo shop
  $("#demoBtn").addEventListener("click", async () => {
    busy($("#demoBtn"), true, t("checking"));
    try { const r = await api("/api/auth/demo"); goApp(r.shop); }
    catch (e) { toast(errText(e)); busy($("#demoBtn"), false); }
  });

  // ------------------------------------------------------------- boot
  (async function init() {
    applyUi();
    try { const r = await fetch("/api/auth/config"); S.cfg = await r.json(); }
    catch { S.cfg = { otp_mode: "demo", demo_mode: false, resend_after: 30 }; toast(t("e_network")); }
    $("#demoBox").hidden = !S.cfg.demo_mode;
    S.lang = null;           // a new shop always picks its language itself (a shared phone may hold someone else's choice)
    renderLangs();
    show("phone");
  })();
})();
