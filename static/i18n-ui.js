/* Words added by the UI cleanup. Kept apart from i18n.js so design changes never clash with other work there. */
(function () {
  const ADD = {
    hi: { msg_preview: "संदेश देखें" },
    en: { msg_preview: "See the message" },
    ta: { msg_preview: "செய்தியைப் பாருங்கள்" },
    mr: { msg_preview: "संदेश पहा" },
    bn: { msg_preview: "মেসেজ দেখুন" },
  };
  const I = window.BK_I18N || {};
  for (const [lang, words] of Object.entries(ADD)) I[lang] = Object.assign({}, words, I[lang] || {});
})();
