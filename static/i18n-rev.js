// Words for the reviewer fixes: Home tab, saved prices, rate and total, purchase bills, PDF invoice, GST number.
(function () {
  const NEW = {
    hi: {
      saved_price: "सेव दाम", inv_link: "बिल (PDF)", inv_pdf: "📄 PDF बिल", edit: "बदलें",
      undo_entry: "वापस लें", undo_move_q: "यह स्टॉक एंट्री वापस लें? स्टॉक उतना घट/बढ़ जाएगा, रिकॉर्ड रहेगा।",
      p_price: "बेचने का दाम ₹ (एक का)", p_price_note: "बिल में दाम न बोलें तो यही लगेगा। नया दाम बोलेंगे तो अपने-आप बदल जाएगा।",
      p_rate: "खरीद दाम ₹ (एक का)", p_total: "कुल ₹", p_qty_short: "मात्रा", p_rate_short: "दाम ₹", p_total_short: "कुल ₹",
      pur_btn: "🧾 खरीद बिल", pur_title: "🧾 खरीद बिल (सप्लायर से माल)", pur_sup: "सप्लायर", pur_no: "बिल नंबर",
      pur_item: "सामान", pur_item_ph: "जैसे Maggi", pur_add: "+ और सामान",
      pur_paid: "अभी कितना दिया ₹ (बाकी सप्लायर के खाते में)", pur_note: "सेव करते ही हर सामान का स्टॉक बढ़ जाएगा।",
      pur_fill: "हर लाइन में सामान और मात्रा भरें।", pur_saved: "✓ {n} सामान स्टॉक में जुड़े · {name} का बाकी {bal}",
      s_sarvam_mic: "Sarvam माइक (टेस्ट)", s_sarvam_mic_sub: "इस फ़ोन पर Sarvam सुनेगा। गड़बड़ हो तो बंद कर दें, ब्राउज़र माइक वापस आ जाएगा।",
      sv_title: "दुकान में स्टॉक की कीमत", sv_method: "खरीद दाम पर, औसत तरीके से", sv_nocost: "{n} सामान का खरीद दाम नहीं डला", sv_cost: "लागत",
      s_theme: "रंग (थीम)", th_light: "☀️ लाइट", th_dark: "🌙 डार्क", th_auto: "📱 फ़ोन जैसा",
      remove: "हटाएँ", p_gstin: "GST नंबर (GST में रजिस्टर्ड हों तो)",
      pe_invalid_gstin: "GST नंबर सही नहीं लगता। 15 अक्षर ध्यान से देखें, जैसे 22AAAAA0000A1Z5",
    },
    en: {
      saved_price: "saved price", inv_link: "Invoice (PDF)", inv_pdf: "📄 PDF invoice", edit: "Edit",
      undo_entry: "Undo", undo_move_q: "Undo this stock entry? Stock changes back by that much; the record stays.",
      p_price: "Selling price ₹ (one unit)", p_price_note: "Used when no price is said while billing. Say a new price and it updates by itself.",
      p_rate: "Cost ₹ (one unit)", p_total: "Total ₹", p_qty_short: "Qty", p_rate_short: "Rate ₹", p_total_short: "Total ₹",
      pur_btn: "🧾 Purchase bill", pur_title: "🧾 Purchase bill (goods from a supplier)", pur_sup: "Supplier", pur_no: "Bill number",
      pur_item: "Item", pur_item_ph: "e.g. Maggi", pur_add: "+ Add item",
      pur_paid: "Paid now ₹ (the rest goes on the supplier's khata)", pur_note: "Saving adds every item to stock.",
      pur_fill: "Fill in the item and quantity on each line.", pur_saved: "✓ {n} items added to stock · {name} balance {bal}",
      s_sarvam_mic: "Sarvam mic (test)", s_sarvam_mic_sub: "Sarvam listens on this phone. Turn it off to go back to the browser mic.",
      sv_title: "Stock value", sv_method: "at cost, weighted average", sv_nocost: "{n} items have no purchase cost", sv_cost: "cost",
      s_theme: "Theme", th_light: "☀️ Light", th_dark: "🌙 Dark", th_auto: "📱 Same as phone",
      remove: "Remove", p_gstin: "GST number (if registered)",
      pe_invalid_gstin: "That GST number doesn't look right. Check all 15 characters, e.g. 22AAAAA0000A1Z5",
    },
    mr: {
      saved_price: "सेव दर", inv_pdf: "📄 PDF बिल", edit: "बदला", undo_entry: "परत घ्या",
      pur_btn: "🧾 खरेदी बिल", pur_title: "🧾 खरेदी बिल (सप्लायरकडून माल)", pur_sup: "सप्लायर", pur_no: "बिल नंबर",
      s_theme: "रंग (थीम)", th_light: "☀️ लाइट", th_dark: "🌙 डार्क", th_auto: "📱 फोनप्रमाणे",
      p_price: "विक्री दर ₹ (एकाचा)", p_rate: "खरेदी दर ₹ (एकाचा)", p_total: "एकूण ₹",
    },
    bn: { saved_price: "সেভ করা দাম", inv_pdf: "📄 PDF বিল", edit: "বদলান", pur_btn: "🧾 কেনার বিল" },
    ta: { saved_price: "சேமித்த விலை", inv_pdf: "📄 PDF பில்", edit: "மாற்று", pur_btn: "🧾 கொள்முதல் பில்" },
  };
  // the first tab is the home screen: a house, not a mic (the mic button is the big one in the middle)
  const HOME = { hi: "🏠 होम", en: "🏠 Home", mr: "🏠 होम", bn: "🏠 হোম", ta: "🏠 முகப்பு", te: "🏠 హోమ్", kn: "🏠 ಹೋಮ್" };
  const I = window.BK_I18N || {};
  for (const [lang, words] of Object.entries(NEW)) I[lang] = Object.assign({}, words, I[lang] || {});
  for (const [lang, word] of Object.entries(HOME)) if (I[lang]) I[lang].tab_talk = word;
})();
