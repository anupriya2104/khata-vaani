/* Khata Vaani intro (about 3.5 s, any tap skips it).
   A red बही-खाता rises and opens, a pen rests on it. With each note of the tune a letter jumps out of the
   pages (खा, ता, वा, णी), other letters and ₹ signs fly out too, they all swirl around the book in different
   ways, and on the long last note the four come together as "खाता वाणी"; the pen underlines it.
   The tune (flute + piano, our own) is static/intro.mp3. Browsers only play sound after a tap, so:
   - on page load (once per session) the intro plays silently;
   - on the very first language pick (a tap) the app calls kvIntro({ sound: true }) and it plays with music. */
(function () {
  "use strict";
  const ss = {
    get(k) { try { return sessionStorage.getItem(k); } catch (_) { return null; } },
    set(k, v) { try { sessionStorage.setItem(k, v); } catch (_) { /* private mode */ } },
  };
  const ls = (k) => { try { return localStorage.getItem(k); } catch (_) { return null; } };
  const speakOn = () => { try { return JSON.parse(ls("bk_speak") ?? "true") !== false; } catch (_) { return true; } };
  const calm = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
  const AUDIO_AT = 900;                         // ms: the book is open, the flute starts
  const NOTES = [0, 500, 1050, 1750];           // the four syllables inside the tune (ms)
  const SETTLE = AUDIO_AT + 3300;               // letters are in place while "णी…" still rings
  const END = SETTLE + 1200;

  const css = `
  #kvIntro{position:fixed;inset:0;z-index:9999;background:radial-gradient(circle at 50% 70%,#9b2c19,#7a1f12 55%,#3f1008);
    color:#fff3dc;transition:opacity .6s ease;overflow:hidden;font-family:"Tiro Devanagari Hindi",Mukta,serif;touch-action:none}
  #kvIntro.out{opacity:0;pointer-events:none}
  #kvIntro .ki-stage{position:absolute;left:50%;top:0;bottom:0;width:360px;margin-left:-180px}
  /* the book */
  #kvIntro .ki-book{position:absolute;left:50%;top:66%;width:250px;height:150px;margin-left:-125px;perspective:900px;
    opacity:0;transform:translate(-62px,40px) scale(.85);animation:ki-rise .8s ease-out forwards}
  #kvIntro .ki-spin{position:absolute;inset:0;transform-style:preserve-3d}
  #kvIntro .ki-page{position:absolute;top:0;width:50%;height:100%;background:#fbf3dc;
    background-image:repeating-linear-gradient(transparent 0 15px,rgba(122,31,18,.18) 15px 16px);
    box-shadow:inset 0 0 12px rgba(122,31,18,.15)}
  #kvIntro .ki-page.l{left:0;border-radius:8px 2px 2px 8px;box-shadow:inset -10px 0 14px -8px rgba(0,0,0,.25)}
  #kvIntro .ki-page.r{right:0;border-radius:2px 8px 8px 2px;box-shadow:inset 10px 0 14px -8px rgba(0,0,0,.25)}
  #kvIntro .ki-page.l,#kvIntro .ki-back{opacity:0;animation:ki-fade .3s ease-out .45s forwards}
  #kvIntro .ki-page.l::after{content:"";position:absolute;right:14px;top:10px;bottom:10px;border-right:1.5px solid rgba(200,54,29,.45)}
  #kvIntro .ki-glow{position:absolute;left:50%;top:50%;width:10px;height:10px;margin:-5px;border-radius:50%;
    box-shadow:0 0 60px 40px rgba(255,209,102,.0);animation:ki-glow 1.6s ease-out .45s forwards}
  #kvIntro .ki-cover{position:absolute;right:0;top:-3px;width:51%;height:calc(100% + 6px);transform-origin:left center;
    background:linear-gradient(135deg,#c0392b,#8e1f14);border-radius:3px 10px 10px 3px;
    box-shadow:inset 0 0 0 4px #8e1f14,inset 0 0 0 6px #f0a81c,0 10px 24px -8px rgba(0,0,0,.6);
    display:grid;place-items:center;color:#f6c453;font-size:46px;backface-visibility:hidden;
    animation:ki-open .55s cubic-bezier(.5,0,.3,1) .25s forwards}
  #kvIntro .ki-cover::before{content:"";position:absolute;left:-2px;top:46%;width:60%;height:3px;background:#f0a81c;border-radius:2px}
  #kvIntro .ki-back{position:absolute;left:-3px;top:-3px;width:51%;height:calc(100% + 6px);border-radius:10px 3px 3px 10px;
    background:linear-gradient(135deg,#a8301f,#7a1a10);z-index:-1}
  #kvIntro .ki-pen{position:absolute;right:-26px;top:16px;width:120px;height:12px;transform:rotate(-28deg);transform-origin:right center;
    opacity:0;animation:ki-fade .3s ease-out .75s forwards}
  /* letters and title */
  #kvIntro .ki-l{position:absolute;left:0;top:0;font-size:34px;line-height:1;white-space:nowrap;will-change:transform,opacity;
    opacity:0;color:#fff3dc;text-shadow:0 2px 10px rgba(0,0,0,.35)}
  #kvIntro .ki-l.d{font-size:24px;color:#ffd98a}
  #kvIntro .ki-title{position:absolute;left:0;right:0;top:28%;text-align:center;font-size:48px;letter-spacing:1px;white-space:nowrap;visibility:hidden}
  #kvIntro .ki-line{position:absolute;left:50%;top:calc(28% + 62px);width:210px;margin-left:-105px;height:14px;overflow:visible}
  #kvIntro .ki-line path{stroke:#f6c453;stroke-width:3;fill:none;stroke-linecap:round;stroke-dasharray:240;stroke-dashoffset:240}
  #kvIntro .ki-tag{position:absolute;left:0;right:0;top:calc(28% + 84px);text-align:center;font:500 16px/1.2 Mukta,system-ui,sans-serif;
    color:#ffd98a;letter-spacing:.3px;opacity:0}
  @keyframes ki-rise{0%{opacity:0;transform:translate(-62px,40px) scale(.85)}40%{opacity:1;transform:translate(-62px,0) scale(1)}100%{opacity:1;transform:none}}
  @keyframes ki-open{to{transform:rotateY(-178deg)}}
  @keyframes ki-glow{30%{box-shadow:0 0 70px 50px rgba(255,209,102,.45)}100%{box-shadow:0 0 90px 30px rgba(255,209,102,.12)}}
  @keyframes ki-fade{to{opacity:1}}`;

  let running = null;
  window.kvIntro = function ({ sound = false, into = "" } = {}) {
    if (running) return running;
    ss.set("kv_intro", "1");
    running = new Promise((resolve) => {
      const st = document.createElement("style"); st.textContent = css; document.head.appendChild(st);
      const el = document.createElement("div"); el.id = "kvIntro"; el.setAttribute("aria-hidden", "true");
      const penSvg = `<svg class="ki-pen" viewBox="0 0 120 12"><rect x="10" y="2" width="96" height="8" rx="4" fill="#1d2740"/>
        <rect x="80" y="2" width="14" height="8" fill="#f0a81c"/><path d="M10 2 L0 6 L10 10 Z" fill="#e8d3a6"/><circle cx="1.5" cy="6" r="1.4" fill="#1d2740"/></svg>`;
      el.innerHTML = `<div class="ki-stage">
          <div class="ki-book"><div class="ki-spin"><div class="ki-back"></div><div class="ki-page l"></div><div class="ki-page r"></div><div class="ki-glow"></div>
            <div class="ki-cover"><svg viewBox="0 0 40 52" width="38" height="50" aria-hidden="true"><defs><linearGradient id="kim" x1="0" x2="1"><stop offset="0" stop-color="#ffe7a0"/><stop offset=".45" stop-color="#f6c453"/><stop offset="1" stop-color="#b9790c"/></linearGradient></defs><rect x="12" y="2" width="16" height="28" rx="8" fill="url(#kim)"/><rect x="11.4" y="20" width="17.2" height="3" rx="1.5" fill="#fff0bd"/><path d="M6 22 a14 14 0 0 0 28 0" fill="none" stroke="#e0a321" stroke-width="3"/><path d="M20 36 v10 M13 48 h14" stroke="#e0a321" stroke-width="3" stroke-linecap="round"/></svg></div>${penSvg}</div></div>
          <div class="ki-title" id="kiTitle"></div>
          <svg class="ki-line" viewBox="0 0 210 14"><path d="M4 9 C 60 2, 150 14, 206 5"/></svg>
          <div class="ki-tag">बोलो, हिसाब लिखो</div></div>`;
      document.body.appendChild(el);
      const stage = el.querySelector(".ki-stage");
      // once open, the book leans back and turns round slowly (3D), then stands up again as the name forms
      if (!calm) el.querySelector(".ki-spin").animate([
        { transform: "rotateX(0deg) rotateZ(0deg)" },
        { transform: "rotateX(58deg) rotateZ(-40deg)", offset: 0.18 },
        { transform: "rotateX(62deg) rotateZ(-200deg)", offset: 0.6 },
        { transform: "rotateX(55deg) rotateZ(-340deg)", offset: 0.88 },
        { transform: "rotateX(0deg) rotateZ(-360deg)" },
      ], { duration: SETTLE - 750 + 300, delay: 750, easing: "ease-in-out", fill: "forwards" });

      // where each syllable ends: lay the title out invisibly and measure it
      const SYL = ["खा", "ता", " ", "वा", "णी"];
      const title = el.querySelector("#kiTitle");
      title.innerHTML = SYL.map((s) => `<span>${s === " " ? "&nbsp;" : s}</span>`).join("");
      const sRect = stage.getBoundingClientRect();
      const spans = [...title.children];
      const home = { x: sRect.width / 2, y: sRect.height * 0.76 };            // the open pages
      const orbit = { x: sRect.width / 2, y: sRect.height * 0.50 };           // letters swirl around here
      const anims = [];
      const fly = (txt, cls, startMs, target, i, n) => {
        const s = document.createElement("span"); s.className = "ki-l " + cls; s.textContent = txt;
        stage.appendChild(s);
        const w = s.offsetWidth, h = s.offsetHeight;
        const P = (x, y, sc = 1, rot = 0, op = 1) => ({ transform: `translate(${x - w / 2}px,${y - h / 2}px) scale(${sc}) rotate(${rot}deg)`, opacity: op });
        // every letter moves its own way: direction, radius, wobble and spin differ
        const dir = i % 2 ? 1 : -1, r = 70 + ((i * 37) % 70), a0 = (i * 83) % 360, spin = ((i * 53) % 50) - 25;
        const pt = (deg, rr) => { const a = (deg * Math.PI) / 180; return [orbit.x + Math.cos(a) * rr * 1.25, orbit.y + Math.sin(a) * rr * 0.8]; };
        const frames = [P(home.x, home.y, 0.2, 0, 0), P(home.x + dir * 10, home.y - 46, 0.75, 0, 0.9)];
        const steps = 4 + (i % 3);
        for (let k = 0; k <= steps; k++) {
          const [x, y] = pt(a0 + dir * k * (300 / steps), r + Math.sin(k + i) * 18);
          frames.push(P(x, y, k === 0 ? 1.15 : 1, spin * (k % 2 ? 1 : -1), 1));
        }
        if (target) frames.push(P(target.x, target.y, 1, 0, 1));
        else { const [x, y] = pt(a0 + dir * 360, r + 120); frames.push(P(x, y, 0.6, spin * 2, 0)); }
        const dur = Math.max(600, (calm ? 300 : SETTLE) - startMs);
        anims.push(s.animate(frames, { duration: dur, delay: startMs, easing: "ease-in-out", fill: "forwards" }));
        return s;
      };
      const flown = [];
      // the four syllables leave the book on the four notes
      const sylSpans = spans.filter((_, i) => SYL[i] !== " ");
      const sylTxt = SYL.filter((s) => s !== " ");
      sylTxt.forEach((txt, i) => {
        const r = sylSpans[i].getBoundingClientRect();
        flown[i] = fly(txt, "", AUDIO_AT + NOTES[i], { x: r.left - sRect.left + r.width / 2, y: r.top - sRect.top + r.height / 2 }, i, 4);
      });
      // other letters, numbers and ₹ burst out between the notes and fly away
      ["क", "₹", "ग", "१", "म", "₹", "अ", "५", "ल", "०", "स", "₹"].forEach((txt, j) =>
        fly(txt, "d", AUDIO_AT + 150 + j * 170, null, j + 5, 12));
      // the underline and the tag line
      setTimeout(() => {
        // the four letters join into one written word (the top line runs through, like handwriting)
        title.style.visibility = "visible";
        title.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 260, fill: "forwards" });
        flown.forEach((f) => f && f.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 260, fill: "forwards" }));
        const p = el.querySelector(".ki-line path");
        p && p.animate([{ strokeDashoffset: 240 }, { strokeDashoffset: 0 }], { duration: 380, easing: "ease-out", fill: "forwards" });
        el.querySelector(".ki-tag").animate([{ opacity: 0, transform: "translateY(6px)" }, { opacity: 1, transform: "none" }],
          { duration: 350, delay: 180, fill: "forwards" });
        el.querySelector(".ki-book").animate([{ opacity: 1 }, { opacity: 0.25 }], { duration: 400, fill: "forwards" });
      }, calm ? 200 : SETTLE);

      let audio = null, blocked = false;
      const t0 = performance.now();
      const hint = document.createElement("div");
      hint.style.cssText = "position:absolute;left:0;right:0;bottom:calc(28px + env(safe-area-inset-bottom));text-align:center;font:500 14px Mukta,system-ui,sans-serif;color:#ffd98a;opacity:0;transition:opacity .3s";
      hint.textContent = "🔊 आवाज़ के लिए छुएँ · Tap for sound";
      if (sound && speakOn() && !calm) {
        try {
          audio = new Audio("/static/intro.mp3"); audio.volume = 0.8; audio.preload = "auto";
          setTimeout(() => {
            if (gone) return;
            audio.play().catch(() => { blocked = true; el.appendChild(hint); requestAnimationFrame(() => { hint.style.opacity = "1"; }); });
          }, AUDIO_AT);
        } catch (_) { audio = null; }
      }
      // tap while the tune is blocked: start it from where the animation is
      const unblock = () => {
        blocked = false; hint.style.opacity = "0";
        try { audio.currentTime = Math.max(0, (performance.now() - t0 - AUDIO_AT) / 1000); audio.play().catch(() => {}); } catch (_) { /* */ }
      };
      let gone = false;
      const end = () => {
        if (gone) return; gone = true;
        // first the book and the name fade away, then the maroon screen softly fades into the app
        stage.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 450, easing: "ease-in", fill: "forwards" });
        if (into === "app") ss.set("kv_fadein", "1");
        else setTimeout(() => el.classList.add("out"), 420);
        if (audio) { const a = audio; const fade = setInterval(() => { a.volume = Math.max(0, a.volume - 0.1); if (a.volume <= 0.01) { a.pause(); clearInterval(fade); } }, 40); }
        if (into === "app") { setTimeout(resolve, 460); return; }
        setTimeout(() => { anims.forEach((a) => a.cancel()); el.remove(); st.remove(); running = null; resolve(); }, 1050);
      };
      el.addEventListener("pointerdown", () => { if (blocked && audio) unblock(); else end(); });
      setTimeout(end, calm ? 900 : END);
    });
    return running;
  };
  // old name, still used by app.js: plays the intro with the tune, returns how long to wait before speaking
  window.kvChime = function () { return 0; };   // old hook in app.js: the intro already played when the app opened

  // arriving in the app straight from the intro: the same maroon screen softly fades into the app
  const inApp = !/^\/login/.test(location.pathname);
  if (inApp && ss.get("kv_fadein")) {
    ss.set("kv_fadein", "");
    const cover = () => {
      const c = document.createElement("div");
      c.style.cssText = "position:fixed;inset:0;z-index:9999;background:radial-gradient(circle at 50% 70%,#9b2c19,#7a1f12 55%,#3f1008);transition:opacity .7s ease;pointer-events:none";
      document.body.appendChild(c);
      requestAnimationFrame(() => setTimeout(() => { c.style.opacity = "0"; setTimeout(() => c.remove(), 800); }, 250));
    };
    if (document.body) cover(); else document.addEventListener("DOMContentLoaded", cover);
    return;
  }
  // every time the app is opened (once per session): first time it fades into the login page, after that
  // straight into the app. The flute plays wherever the phone allows it (an installed app may play sound on
  // its own; a browser tab usually stays silent until the first tap).
  if (ss.get("kv_intro") || new URLSearchParams(location.search).has("nointro")) return;
  const go = () => window.kvIntro({ sound: true });
  if (document.body) go(); else document.addEventListener("DOMContentLoaded", go);
})();
