/* GST: a supplier's GSTIN (stock authenticity) and the shop's own GSTIN on customers' bills */
(function () {
  const add = {
    hi: { gst_warn: "⚠ ढाँचा सही है, पर आख़िरी अक्षर (चेक डिजिट) मेल नहीं खाता — सेव हो जाएगा, GST पोर्टल पर जाँच लें", gst_ph: "GSTIN (15 अक्षर, वैकल्पिक)", gst_ok: "✓ GSTIN सही बना है", gst_bad: "✗ GSTIN गलत लगता है — 15 अक्षर जाँचें",
      gst_verify: "GST वेरिफ़ाई करें ↗", gst_copied: "GSTIN कॉपी हो गया — पोर्टल पर पेस्ट करें", gst_badge: "🛡 GST",
      gst_stock_h: "🛡 माल की असलियत", gst_stock_n: "{ok} में से {n} सप्लायर GST वाले हैं", gst_stock_none: "सप्लायर का GSTIN जोड़ें — असली माल का सबूत, आपके और ग्राहक दोनों के लिए",
      gst_stock_go: "सप्लायर देखें", gst_bill: "दुकान GSTIN: {g} · जाँचें: {u}", gst_edit: "GSTIN", sup_edit: "✏️ नंबर / UPI / GSTIN बदलें" },
    en: { gst_warn: "⚠ Format is right but the last (check) character doesn't match — it will be saved; please verify on the GST portal", gst_ph: "GSTIN (15 characters, optional)", gst_ok: "✓ GSTIN format is valid", gst_bad: "✗ GSTIN looks wrong — check the 15 characters",
      gst_verify: "Verify GST ↗", gst_copied: "GSTIN copied — paste it on the portal", gst_badge: "🛡 GST",
      gst_stock_h: "🛡 Stock authenticity", gst_stock_n: "{n} of {ok} suppliers have a GSTIN", gst_stock_none: "Add your suppliers' GSTIN — proof of genuine stock, for you and your customers",
      gst_stock_go: "See suppliers", gst_bill: "Shop GSTIN: {g} · verify: {u}", gst_edit: "GSTIN", sup_edit: "✏️ Change number / UPI / GSTIN" },
    mr: { gst_warn: "⚠ रचना बरोबर, पण शेवटचे अक्षर (चेक डिजिट) जुळत नाही — सेव्ह होईल, GST पोर्टलवर तपासा", gst_ph: "GSTIN (15 अक्षरे, ऐच्छिक)", gst_ok: "✓ GSTIN बरोबर आहे", gst_bad: "✗ GSTIN चुकीचा वाटतो — 15 अक्षरे तपासा",
      gst_verify: "GST तपासा ↗", gst_copied: "GSTIN कॉपी झाला — पोर्टलवर पेस्ट करा", gst_badge: "🛡 GST",
      gst_stock_h: "🛡 मालाची खात्री", gst_stock_n: "{ok} पैकी {n} पुरवठादारांचा GSTIN आहे", gst_stock_none: "पुरवठादारांचा GSTIN जोडा — खऱ्या मालाचा पुरावा, तुमच्यासाठी आणि ग्राहकांसाठी",
      gst_stock_go: "पुरवठादार पहा", gst_bill: "दुकान GSTIN: {g} · तपासा: {u}", gst_edit: "GSTIN", sup_edit: "✏️ नंबर / UPI / GSTIN बदला" },
    ta: { gst_warn: "⚠ வடிவம் சரி, ஆனால் கடைசி (சரிபார்ப்பு) எழுத்து பொருந்தவில்லை — சேமிக்கப்படும், GST போர்ட்டலில் சரிபார்க்கவும்", gst_ph: "GSTIN (15 எழுத்து, விருப்பம்)", gst_ok: "✓ GSTIN சரி", gst_bad: "✗ GSTIN தவறு போல — 15 எழுத்தை சரிபார்க்கவும்",
      gst_verify: "GST சரிபார் ↗", gst_copied: "GSTIN நகலெடுக்கப்பட்டது — போர்ட்டலில் ஒட்டவும்", gst_badge: "🛡 GST",
      gst_stock_h: "🛡 சரக்கின் உண்மை", gst_stock_n: "{ok} இல் {n} சப்ளையர்களுக்கு GSTIN உள்ளது", gst_stock_none: "சப்ளையர் GSTIN சேர்க்கவும் — உண்மையான சரக்குக்கான சான்று",
      gst_stock_go: "சப்ளையர்கள்", gst_bill: "கடை GSTIN: {g} · சரிபார்: {u}", gst_edit: "GSTIN", sup_edit: "✏️ எண் / UPI / GSTIN மாற்று" },
    bn: { gst_warn: "⚠ গঠন ঠিক, কিন্তু শেষ (চেক) অক্ষর মিলছে না — সেভ হবে, GST পোর্টালে যাচাই করুন", gst_ph: "GSTIN (15 অক্ষর, ঐচ্ছিক)", gst_ok: "✓ GSTIN ঠিক আছে", gst_bad: "✗ GSTIN ভুল মনে হচ্ছে — 15 অক্ষর দেখুন",
      gst_verify: "GST যাচাই ↗", gst_copied: "GSTIN কপি হয়েছে — পোর্টালে পেস্ট করুন", gst_badge: "🛡 GST",
      gst_stock_h: "🛡 মালের আসলত্ব", gst_stock_n: "{ok} জনের মধ্যে {n} সাপ্লায়ারের GSTIN আছে", gst_stock_none: "সাপ্লায়ারের GSTIN যোগ করুন — আসল মালের প্রমাণ",
      gst_stock_go: "সাপ্লায়ার দেখুন", gst_bill: "দোকান GSTIN: {g} · যাচাই: {u}", gst_edit: "GSTIN", sup_edit: "✏️ নম্বর / UPI / GSTIN বদলান" },
  };
  for (const [k, v] of Object.entries(add)) Object.assign(window.BK_I18N[k] = window.BK_I18N[k] || {}, v);
})();
