/* Words added by the UI cleanup. Kept apart from i18n.js so design changes never clash with other work there. */
(function () {
  const ADD = {
    hi: { msg_preview: "संदेश देखें", more_opts: "और विकल्प", server_waking: "सर्वर जाग रहा है, कुछ सेकंड रुकिए…" },
    en: { msg_preview: "See the message", more_opts: "More options", server_waking: "Waking the server, a few seconds…" },
    ta: { msg_preview: "செய்தியைப் பாருங்கள்", more_opts: "மேலும்", server_waking: "சர்வர் தொடங்குகிறது, சில வினாடிகள்…" },
    mr: { msg_preview: "संदेश पहा", more_opts: "आणखी पर्याय", server_waking: "सर्व्हर सुरू होत आहे, काही सेकंद थांबा…" },
    bn: { msg_preview: "মেসেজ দেখুন", more_opts: "আরও বিকল্প", server_waking: "সার্ভার চালু হচ্ছে, কয়েক সেকেন্ড…" },
    te: { msg_preview: "సందేశం చూడండి", more_opts: "మరిన్ని ఎంపికలు", server_waking: "సర్వర్ మొదలవుతోంది, కొన్ని సెకన్లు…" },
    kn: { msg_preview: "ಸಂದೇಶ ನೋಡಿ", more_opts: "ಇನ್ನಷ್ಟು ಆಯ್ಕೆಗಳು", server_waking: "ಸರ್ವರ್ ಆರಂಭವಾಗುತ್ತಿದೆ, ಕೆಲವು ಸೆಕೆಂಡು…" },
  };
  // the reminder message can be changed before it is sent
  const EDIT = {
    hi: "✏️ भेजने से पहले संदेश बदल सकते हैं", en: "✏️ You can change the message before sending",
    ta: "✏️ அனுப்பும் முன் செய்தியை மாற்றலாம்", mr: "✏️ पाठवण्याआधी संदेश बदलू शकता",
    bn: "✏️ পাঠানোর আগে মেসেজ বদলাতে পারেন", te: "✏️ పంపే ముందు సందేశం మార్చవచ్చు", kn: "✏️ ಕಳುಹಿಸುವ ಮೊದಲು ಸಂದೇಶ ಬದಲಿಸಬಹುದು",
  };
  for (const [lang, w] of Object.entries(EDIT)) ADD[lang] = Object.assign(ADD[lang] || {}, { msg_edit_hint: w });
  // renamed texts: these replace the older wording in i18n.js
  const RENAME = {
    hi: { share_qr: "📤 QR से पैसे माँगें" },
    en: { share_qr: "📤 Ask to pay by QR" },
    ta: { share_qr: "📤 QR மூலம் பணம் கேளுங்கள்" },
    mr: { share_qr: "📤 QR ने पैसे मागा" },
    bn: { share_qr: "📤 QR দিয়ে টাকা চান" },
    te: { share_qr: "📤 QR తో డబ్బు అడగండి" },
    kn: { share_qr: "📤 QR ಮೂಲಕ ಹಣ ಕೇಳಿ" },
  };

  // settings groups + in-app input sheet
  const SET = {
    hi: { set_voice: "आवाज़", set_entries: "एंट्री", set_dev: "डेवलपर जानकारी", ask_ph: "रकम लिखिए", ask_ok: "ठीक है", ask_cancel: "रद्द" },
    en: { set_voice: "Voice", set_entries: "Entries", set_dev: "Developer info", ask_ph: "Enter amount", ask_ok: "OK", ask_cancel: "Cancel" },
    ta: { set_voice: "குரல்", set_entries: "பதிவுகள்", set_dev: "டெவலப்பர் தகவல்", ask_ph: "தொகை எழுதுங்கள்", ask_ok: "சரி", ask_cancel: "ரத்து" },
    mr: { set_voice: "आवाज", set_entries: "नोंदी", set_dev: "डेव्हलपर माहिती", ask_ph: "रक्कम लिहा", ask_ok: "ठीक आहे", ask_cancel: "रद्द" },
    bn: { set_voice: "ভয়েস", set_entries: "এন্ট্রি", set_dev: "ডেভেলপার তথ্য", ask_ph: "টাকা লিখুন", ask_ok: "ঠিক আছে", ask_cancel: "বাতিল" },
    te: { set_voice: "వాయిస్", set_entries: "ఎంట్రీలు", set_dev: "డెవలపర్ సమాచారం", ask_ph: "మొత్తం రాయండి", ask_ok: "సరే", ask_cancel: "రద్దు" },
    kn: { set_voice: "ಧ್ವನಿ", set_entries: "ನಮೂದುಗಳು", set_dev: "ಡೆವಲಪರ್ ಮಾಹಿತಿ", ask_ph: "ಮೊತ್ತ ಬರೆಯಿರಿ", ask_ok: "ಸರಿ", ask_cancel: "ರದ್ದು" },
  };
  const HERO = {
    hi: { hero_say: "दबाइए और बोलिए", hero_try: "जैसे —", hero_ex1: "रमेश को 50 उधार", hero_ex2: "अनूप ने 100 दिए", hero_ex3: "रमेश का कितना बाकी है", hero_ex4: "याद दिलाओ" },
    en: { hero_say: "Tap and speak", hero_try: "Try —", hero_ex1: "Ramesh 50 on credit", hero_ex2: "Anup paid 100", hero_ex3: "How much does Ramesh owe", hero_ex4: "Send reminders" },
    ta: { hero_say: "அழுத்தி பேசுங்கள்", hero_try: "உதாரணம் —", hero_ex1: "ரமேஷ் 50 கடன்", hero_ex2: "அனுப் 100 கொடுத்தார்", hero_ex3: "ரமேஷ் எவ்வளவு பாக்கி", hero_ex4: "நினைவூட்டு" },
    mr: { hero_say: "दाबा आणि बोला", hero_try: "जसे —", hero_ex1: "रमेशला 50 उधार", hero_ex2: "अनूपने 100 दिले", hero_ex3: "रमेशचे किती बाकी", hero_ex4: "आठवण करा" },
    bn: { hero_say: "চাপুন আর বলুন", hero_try: "যেমন —", hero_ex1: "রমেশকে 50 ধার", hero_ex2: "অনুপ 100 দিল", hero_ex3: "রমেশের কত বাকি", hero_ex4: "মনে করাও" },
    te: { hero_say: "నొక్కి మాట్లాడండి", hero_try: "ఉదా —", hero_ex1: "Ramesh ko 50 udhaar", hero_ex2: "Anup ne 100 diye", hero_ex3: "Ramesh ka kitna baaki", hero_ex4: "yaad dilao" },
    kn: { hero_say: "ಒತ್ತಿ ಮಾತನಾಡಿ", hero_try: "ಉದಾ —", hero_ex1: "Ramesh ko 50 udhaar", hero_ex2: "Anup ne 100 diye", hero_ex3: "Ramesh ka kitna baaki", hero_ex4: "yaad dilao" },
  };
  const LABELS = {
    hi: { s_hands: "जवाब के बाद अपने-आप फिर सुनें", s_always: "हाथ-मुक्त: माइक खुला रहे, सिर्फ़ 'खाता वाणी…' वाली बात ले" },
    en: { s_hands: "Listen again by itself after a reply", s_always: "Hands-free: mic stays on, takes only 'Khata Vaani…' sentences" },
    mr: { s_hands: "उत्तरानंतर आपोआप पुन्हा ऐका", s_always: "हात-मुक्त: माइक चालू, फक्त 'खाता वाणी…' ने सुरू होणारे घेईल" },
  };
  const I = window.BK_I18N || {};
  for (const [lang, words] of Object.entries(HERO)) I[lang] = Object.assign({}, words, I[lang] || {});
  for (const [lang, words] of Object.entries(SET)) I[lang] = Object.assign({}, words, I[lang] || {});
  for (const [lang, words] of Object.entries(ADD)) I[lang] = Object.assign({}, words, I[lang] || {});
  for (const [lang, words] of Object.entries(LABELS)) if (I[lang]) Object.assign(I[lang], words);
  for (const [lang, words] of Object.entries(RENAME)) if (I[lang]) Object.assign(I[lang], words);
})();
