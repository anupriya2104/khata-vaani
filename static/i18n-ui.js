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
  // settings, as in a phone's own settings: a short title, a small line under it, On / Off on the right
  const SET2 = {
    hi: { s2_listen: "जवाब के बाद फिर सुनें", s2_listen_sub: "हर जवाब के बाद माइक अपने-आप खुलेगा", s2_hands: "हाथ-मुक्त", s2_hands_sub: "माइक खुला रहे; पहले “खाता वाणी” बोलें",
      s2_speak: "जवाब बोलकर सुनाएँ", s2_sv_voice: "Sarvam आवाज़ (Bulbul)", s2_sv_voice_sub: "धीमा या बंद हो तो फ़ोन की आवाज़ बोलेगी", s2_sv_mic: "Sarvam माइक (टेस्ट)", s2_sv_mic_sub: "सिर्फ़ इस फ़ोन पर। दिक्कत हो तो अपने-आप फ़ोन का माइक", sv_mic_back: "Sarvam माइक नहीं चला — फ़ोन का माइक चालू", s2_receipt: "WhatsApp रसीद", s2_receipt_sub: "हर एंट्री के बाद ग्राहक को रसीद भेजने का पूछें", s2_safety: "सुरक्षा", s2_pin: "PIN लॉक", s2_on: "चालू", s2_off: "बंद" },
    en: { s2_listen: "Keep listening", s2_listen_sub: "The mic opens again after each reply", s2_hands: "Hands-free", s2_hands_sub: "Mic stays on; say “Khata Vaani” first",
      s2_speak: "Speak replies aloud", s2_sv_voice: "Sarvam voice (Bulbul)", s2_sv_voice_sub: "If slow or down, the phone's own voice speaks", s2_sv_mic: "Sarvam mic (test)", s2_sv_mic_sub: "This phone only. Falls back to the phone's mic on any problem", sv_mic_back: "Sarvam mic failed — using the phone's mic", s2_receipt: "WhatsApp receipt", s2_receipt_sub: "Offer to send one after each entry", s2_safety: "Security", s2_pin: "PIN lock", s2_on: "On", s2_off: "Off" },
    mr: { s2_listen: "उत्तरानंतर पुन्हा ऐका", s2_listen_sub: "प्रत्येक उत्तरानंतर माइक आपोआप सुरू", s2_hands: "हात-मुक्त", s2_hands_sub: "माइक चालू; आधी “खाता वाणी” म्हणा",
      s2_speak: "उत्तर बोलून सांगा", s2_sv_voice: "Sarvam आवाज (Bulbul)", s2_sv_voice_sub: "धीमे किंवा बंद असल्यास फोनचा आवाज", s2_sv_mic: "Sarvam माइक (चाचणी)", s2_sv_mic_sub: "फक्त या फोनवर. अडचण आल्यास आपोआप फोनचा माइक", sv_mic_back: "Sarvam माइक चालला नाही — फोनचा माइक सुरू", s2_receipt: "WhatsApp पावती", s2_receipt_sub: "प्रत्येक नोंदीनंतर पावती पाठवायची का विचारा", s2_safety: "सुरक्षा", s2_pin: "PIN लॉक", s2_on: "चालू", s2_off: "बंद" },
    bn: { s2_listen: "উত্তরের পর আবার শুনবে", s2_listen_sub: "প্রতিটি উত্তরের পর মাইক নিজে খুলবে", s2_hands: "হাত ছাড়া", s2_hands_sub: "মাইক চালু থাকবে; আগে “খাতা বাণী” বলুন",
      s2_speak: "উত্তর বলে শোনাবে", s2_sv_voice: "Sarvam কণ্ঠ (Bulbul)", s2_sv_voice_sub: "ধীর বা বন্ধ হলে ফোনের কণ্ঠ বলবে", s2_sv_mic: "Sarvam মাইক (পরীক্ষা)", s2_sv_mic_sub: "শুধু এই ফোনে। সমস্যা হলে নিজে থেকেই ফোনের মাইক", sv_mic_back: "Sarvam মাইক চলেনি — ফোনের মাইক চালু", s2_receipt: "WhatsApp রসিদ", s2_receipt_sub: "প্রতিটি এন্ট্রির পর রসিদ পাঠাতে জিজ্ঞেস করবে", s2_safety: "নিরাপত্তা", s2_pin: "PIN লক", s2_on: "চালু", s2_off: "বন্ধ" },
    ta: { s2_listen: "பதிலுக்குப் பின் மீண்டும் கேள்", s2_listen_sub: "ஒவ்வொரு பதிலுக்கும் பின் மைக் தானாகத் திறக்கும்", s2_hands: "கை இல்லாமல்", s2_hands_sub: "மைக் திறந்திருக்கும்; முதலில் “காதா வாணி” சொல்லுங்க",
      s2_speak: "பதில்களைச் சொல்", s2_sv_voice: "Sarvam குரல் (Bulbul)", s2_sv_voice_sub: "மெதுவாக/இல்லையெனில் போனின் குரல்", s2_sv_mic: "Sarvam மைக் (சோதனை)", s2_sv_mic_sub: "இந்த போனில் மட்டும். சிக்கல் என்றால் தானாக போனின் மைக்", sv_mic_back: "Sarvam மைக் வேலை செய்யவில்லை — போனின் மைக்", s2_receipt: "WhatsApp ரசீது", s2_receipt_sub: "ஒவ்வொரு பதிவுக்கும் பின் ரசீது அனுப்பவா எனக் கேள்", s2_safety: "பாதுகாப்பு", s2_pin: "PIN பூட்டு", s2_on: "இயக்கம்", s2_off: "நிறுத்தம்" },
    te: { s2_listen: "జవాబు తర్వాత మళ్లీ వినండి", s2_listen_sub: "ప్రతి జవాబు తర్వాత మైక్ తానే తెరుచుకుంటుంది", s2_hands: "హ్యాండ్స్-ఫ్రీ", s2_hands_sub: "మైక్ ఆన్‌లో; ముందు “Khata Vaani” అనండి",
      s2_speak: "జవాబులు చదవండి", s2_sv_voice: "Sarvam voice (Bulbul)", s2_sv_voice_sub: "If slow or down, the phone's own voice speaks", s2_sv_mic: "Sarvam mic (test)", s2_sv_mic_sub: "This phone only. Falls back to the phone's mic on any problem", sv_mic_back: "Sarvam mic failed — using the phone's mic", s2_receipt: "WhatsApp రసీదు", s2_receipt_sub: "ప్రతి ఎంట్రీ తర్వాత రసీదు పంపాలా అని అడుగు", s2_safety: "భద్రత", s2_pin: "PIN లాక్", s2_on: "ఆన్", s2_off: "ఆఫ్" },
    kn: { s2_listen: "ಉತ್ತರದ ನಂತರ ಮತ್ತೆ ಕೇಳಿ", s2_listen_sub: "ಪ್ರತಿ ಉತ್ತರದ ನಂತರ ಮೈಕ್ ತಾನೇ ತೆರೆಯುತ್ತದೆ", s2_hands: "ಹ್ಯಾಂಡ್ಸ್-ಫ್ರೀ", s2_hands_sub: "ಮೈಕ್ ಆನ್; ಮೊದಲು “Khata Vaani” ಎನ್ನಿ",
      s2_speak: "ಉತ್ತರ ಓದಿ ಹೇಳಿ", s2_sv_voice: "Sarvam voice (Bulbul)", s2_sv_voice_sub: "If slow or down, the phone's own voice speaks", s2_sv_mic: "Sarvam mic (test)", s2_sv_mic_sub: "This phone only. Falls back to the phone's mic on any problem", sv_mic_back: "Sarvam mic failed — using the phone's mic", s2_receipt: "WhatsApp ರಸೀದಿ", s2_receipt_sub: "ಪ್ರತಿ ಎಂಟ್ರಿಯ ನಂತರ ರಸೀದಿ ಕಳುಹಿಸಬೇಕೆ ಎಂದು ಕೇಳಿ", s2_safety: "ಭದ್ರತೆ", s2_pin: "PIN ಲಾಕ್", s2_on: "ಆನ್", s2_off: "ಆಫ್" },
  };
  // offline notebook
  const OFF = {
    hi: { off_banner: "📴 इंटरनेट नहीं है · जो लिखेंगे, इसी फ़ोन में सेव रहेगा", off_banner_n: "📴 इंटरनेट नहीं है · {n} एंट्री फ़ोन में सेव",
      off_back: "✅ इंटरनेट आ गया · {n} सेव की हुई एंट्री एक-एक करके पक्की करते हैं",
      off_saved: "⏳ फ़ोन में सेव हो गया। इंटरनेट आते ही पढ़कर सुनाऊँगा, आप 'हाँ' बोलेंगे तब बही में लिखूँगा।",
      off_saved_say: "फ़ोन में सेव हो गया। इंटरनेट आते ही पक्का करेंगे।",
      off_voice: "आवाज़ के लिए इंटरनेट चाहिए। अभी लिखकर बताइए, फ़ोन में सेव रहेगा।", off_wait: "इंटरनेट नहीं है। इंटरनेट आने पर इसका जवाब दीजिए।" },
    en: { off_banner: "📴 No internet · what you type is saved on this phone", off_banner_n: "📴 No internet · {n} entries saved on this phone",
      off_back: "✅ Internet is back · confirming {n} saved entries one by one",
      off_saved: "⏳ Saved on this phone. When the internet is back I'll read it out, and it goes in the ledger only after you say 'yes'.",
      off_saved_say: "Saved on this phone. We'll confirm it when the internet is back.",
      off_voice: "Voice needs internet. Type it for now; it's saved on the phone.", off_wait: "No internet. Answer this once the internet is back." },
    mr: { off_banner: "📴 इंटरनेट नाही · जे लिहाल ते याच फोनमध्ये सेव राहील", off_banner_n: "📴 इंटरनेट नाही · {n} नोंदी फोनमध्ये सेव",
      off_back: "✅ इंटरनेट आले · {n} सेव केलेल्या नोंदी एक-एक करून पक्क्या करू",
      off_saved: "⏳ फोनमध्ये सेव झाले. इंटरनेट आल्यावर वाचून दाखवीन, तुम्ही 'हो' म्हणाल तेव्हा वहीत लिहीन.",
      off_saved_say: "फोनमध्ये सेव झाले. इंटरनेट आल्यावर पक्के करू.",
      off_voice: "आवाजासाठी इंटरनेट लागते. आत्ता लिहून सांगा, फोनमध्ये सेव राहील.", off_wait: "इंटरनेट नाही. इंटरनेट आल्यावर याचे उत्तर द्या." },
    bn: { off_banner: "📴 ইন্টারনেট নেই · যা লিখবেন, এই ফোনে সেভ থাকবে", off_banner_n: "📴 ইন্টারনেট নেই · {n}টি এন্ট্রি ফোনে সেভ",
      off_back: "✅ ইন্টারনেট এসেছে · {n}টি সেভ করা এন্ট্রি একে একে পাকা করি",
      off_saved: "⏳ ফোনে সেভ হল। ইন্টারনেট এলে পড়ে শোনাব, আপনি 'হ্যাঁ' বললে খাতায় লিখব।",
      off_saved_say: "ফোনে সেভ হল। ইন্টারনেট এলে পাকা করব।",
      off_voice: "কথার জন্য ইন্টারনেট লাগে। এখন লিখে দিন, ফোনে সেভ থাকবে।", off_wait: "ইন্টারনেট নেই। ইন্টারনেট এলে উত্তর দিন।" },
    ta: { off_banner: "📴 இணையம் இல்லை · எழுதுவது இந்த போனில் சேமிக்கப்படும்", off_banner_n: "📴 இணையம் இல்லை · {n} பதிவுகள் போனில் சேமிப்பு",
      off_back: "✅ இணையம் வந்தது · சேமித்த {n} பதிவுகளை ஒவ்வொன்றாக உறுதி செய்வோம்",
      off_saved: "⏳ போனில் சேமிக்கப்பட்டது. இணையம் வந்ததும் படித்துக் காட்டுவேன், நீங்கள் 'ஆமா' சொன்ன பிறகுதான் கணக்கில் எழுதுவேன்.",
      off_saved_say: "போனில் சேமிக்கப்பட்டது. இணையம் வந்ததும் உறுதி செய்வோம்.",
      off_voice: "குரலுக்கு இணையம் வேண்டும். இப்போது எழுதுங்க, போனில் சேமிக்கப்படும்.", off_wait: "இணையம் இல்லை. இணையம் வந்ததும் பதில் சொல்லுங்க." },
  };
  const I = window.BK_I18N || {};
  for (const [lang, words] of Object.entries(OFF)) I[lang] = Object.assign({}, words, I[lang] || {});
  for (const [lang, words] of Object.entries(SET2)) I[lang] = Object.assign({}, words, I[lang] || {});
  for (const [lang, words] of Object.entries(HERO)) I[lang] = Object.assign({}, words, I[lang] || {});
  for (const [lang, words] of Object.entries(SET)) I[lang] = Object.assign({}, words, I[lang] || {});
  for (const [lang, words] of Object.entries(ADD)) I[lang] = Object.assign({}, words, I[lang] || {});
  for (const [lang, words] of Object.entries(LABELS)) if (I[lang]) Object.assign(I[lang], words);
  for (const [lang, words] of Object.entries(RENAME)) if (I[lang]) Object.assign(I[lang], words);
})();
