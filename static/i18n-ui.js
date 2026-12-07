/* Words added by the UI cleanup. Kept apart from i18n.js so design changes never clash with other work there. */
(function () {
  const ADD = {
    hi: { msg_preview: "संदेश देखें", more_opts: "और विकल्प" },
    en: { msg_preview: "See the message", more_opts: "More options" },
    ta: { msg_preview: "செய்தியைப் பாருங்கள்", more_opts: "மேலும்" },
    mr: { msg_preview: "संदेश पहा", more_opts: "आणखी पर्याय" },
    bn: { msg_preview: "মেসেজ দেখুন", more_opts: "আরও বিকল্প" },
  };
  // renamed texts: these replace the older wording in i18n.js
  const RENAME = {
    hi: { share_qr: "📤 QR से पैसे माँगें" },
    en: { share_qr: "📤 Ask to pay by QR" },
    ta: { share_qr: "📤 QR மூலம் பணம் கேளுங்கள்" },
    mr: { share_qr: "📤 QR ने पैसे मागा" },
    bn: { share_qr: "📤 QR দিয়ে টাকা চান" },
  };
  const I = window.BK_I18N || {};
  for (const [lang, words] of Object.entries(ADD)) I[lang] = Object.assign({}, words, I[lang] || {});
  for (const [lang, words] of Object.entries(RENAME)) if (I[lang]) Object.assign(I[lang], words);
})();
