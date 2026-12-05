"""Everything the app says, in Hindi, English and Tamil.

Replies are templates, not LLM output: money read back to a shopkeeper must be
exactly what will be saved. Each reply has a display text (₹1,200) and a spoken
text ("1200 रुपये") for TTS. Wording is gender-neutral and uses the respectful
"aap" form; it never guesses gender from a name.
"""
from __future__ import annotations

T: dict[str, dict[str, str]] = {
    "confirm_credit_given": {
        "hi": "{who} — {amount} उधार{item}। पहले {old} बाकी, अब {new} हो जाएगा। सही है? 'हाँ' बोलिए या बदलाव बोलिए।",
        "en": "{who}: {amount} on credit{item}. Balance goes from {old} to {new}. Correct? Say yes, or say what to change.",
        "ta": "{who}: {amount} கடன்{item}. மீதி {old} இலிருந்து {new} ஆகும். சரியா? 'ஆமாம்' சொல்லுங்க, இல்லைன்னா மாற்றம் சொல்லுங்க.",
    },
    "confirm_credit_received": {
        "hi": "{who} से {amount} मिले। पहले {old} बाकी, अब {new} रहेगा। सही है?",
        "en": "{amount} received from {who}. Balance goes from {old} to {new}. Correct?",
        "ta": "{who} இடமிருந்து {amount} வந்தது. மீதி {old} இலிருந்து {new} ஆகும். சரியா?",
    },
    "confirm_sale": {
        "hi": "नकद बिक्री: {amount}{item}। खाते में कुछ नहीं जुड़ेगा। सही है?",
        "en": "Cash sale: {amount}{item}. No balance changes. Correct?",
        "ta": "ரொக்க விற்பனை: {amount}{item}. கணக்கில் மாற்றம் இல்லை. சரியா?",
    },
    "new_account_note": {
        "hi": " (नया खाता{phone})", "en": " (new account{phone})", "ta": " (புது கணக்கு{phone})",
    },
    "saved": {
        "hi": "सेव हो गया। {name} का अब {bal} बाकी है।",
        "en": "Saved. {name} now owes {bal}.",
        "ta": "சேமித்தேன். {name} மீதி இப்போது {bal}.",
    },
    "saved_advance": {
        "hi": "सेव हो गया। {name} का {adv} एडवांस जमा है।",
        "en": "Saved. {name} now has {adv} in advance.",
        "ta": "சேமித்தேன். {name} அட்வான்ஸ் {adv} உள்ளது.",
    },
    "saved_zero": {
        "hi": "सेव हो गया। {name} का हिसाब बराबर है।",
        "en": "Saved. {name}'s account is fully settled.",
        "ta": "சேமித்தேன். {name} கணக்கு சரியாகிவிட்டது.",
    },
    "saved_sale": {"hi": "सेव हो गया।", "en": "Saved.", "ta": "சேமித்தேன்."},
    "ask_amount": {
        "hi": "{who} के लिए कितने रुपये?", "en": "How much for {who}?", "ta": "{who} க்கு எவ்வளவு ரூபாய்?",
    },
    "ask_amount_noname": {"hi": "कितने रुपये?", "en": "How much?", "ta": "எவ்வளவு ரூபாய்?"},
    "ask_customer": {
        "hi": "किसके खाते में लिखूँ? नाम बोलिए।", "en": "Whose account is this? Say the name.",
        "ta": "யாருடைய கணக்கில் எழுதணும்? பெயர் சொல்லுங்க.",
    },
    "ask_type": {
        "hi": "{who}, {amount} — उधार दिया या पैसे मिले?",
        "en": "{who}, {amount} — credit given, or payment received?",
        "ta": "{who}, {amount} — கடன் கொடுத்ததா, பணம் வந்ததா?",
    },
    "choose_customer": {
        "hi": "इस नाम के {n} खाते हैं: {options}। कौन सा? नंबर बोलिए, या 'नया' बोलिए।",
        "en": "There are {n} accounts with this name: {options}. Which one? Say the number, or say 'new'.",
        "ta": "இந்த பெயரில் {n} கணக்குகள்: {options}. எது? எண் சொல்லுங்க, அல்லது 'புது' சொல்லுங்க.",
    },
    "ask_phone": {
        "hi": "{name} नाम पहली बार आया है। इनका मोबाइल नंबर बोलिए या टाइप कीजिए, या 'छोड़ो' बोलिए।",
        "en": "{name} is not in your khata yet. Say or type their mobile number, or say 'skip'.",
        "ta": "{name} பெயர் புதிது. மொபைல் எண் சொல்லுங்க அல்லது டைப் பண்ணுங்க, இல்லைன்னா 'வேண்டாம்' சொல்லுங்க.",
    },
    "phone_invalid": {
        "hi": "यह नंबर सही नहीं लगा: {phone}। 10 अंक, 6 से 9 से शुरू। दोबारा बोलिए या 'छोड़ो'।",
        "en": "That number doesn't look right: {phone}. It needs 10 digits starting with 6 to 9. Try again or say 'skip'.",
        "ta": "இந்த எண் சரியில்லை: {phone}. 6-9 இல் தொடங்கும் 10 இலக்கம் வேண்டும். மீண்டும் சொல்லுங்க அல்லது 'வேண்டாம்'.",
    },
    "ask_nickname": {
        "hi": "कोई पहचान बताइए, जैसे 'दर्ज़ी' या 'मंदिर गली'। या 'छोड़ो' बोलिए।",
        "en": "Give a nickname to tell them apart, like 'tailor' or 'temple street'. Or say 'skip'.",
        "ta": "அடையாளம் சொல்லுங்க, உதா: 'டெய்லர்' அல்லது 'கோவில் தெரு'. இல்லைன்னா 'வேண்டாம்'.",
    },
    "phone_duplicate": {
        "hi": "यह नंबर पहले से {other} के खाते में है ({bal} बाकी)। क्या यह वही ग्राहक हैं?",
        "en": "This number is already on {other}'s account ({bal} due). Is this the same customer?",
        "ta": "இந்த எண் ஏற்கனவே {other} கணக்கில் உள்ளது ({bal} மீதி). அதே நபரா?",
    },
    "overpay": {
        "hi": "{name} का सिर्फ़ {bal} बाकी है, पर {amount} मिले। ऊपर के {extra} एडवांस में लिखूँ?",
        "en": "{name} only owes {bal}, but you received {amount}. Record the extra {extra} as advance?",
        "ta": "{name} மீதி {bal} தான், ஆனால் {amount} வந்தது. கூடுதல் {extra} அட்வான்ஸாக எழுதவா?",
    },
    "overpay_declined": {
        "hi": "ठीक है, सिर्फ़ {bal} जमा होगा। ",
        "en": "Okay, I'll record only {bal}. ",
        "ta": "சரி, {bal} மட்டும் எழுதுகிறேன். ",
    },
    "undo_confirm": {
        "hi": "पिछली एंट्री: {desc}। इसे हटा दूँ? (उल्टी एंट्री लिखी जाएगी, रिकॉर्ड नहीं मिटेगा)",
        "en": "Last entry: {desc}. Undo it? (A reversing entry is added; nothing is erased.)",
        "ta": "கடைசி பதிவு: {desc}. நீக்கவா? (எதிர் பதிவு சேர்க்கப்படும், எதுவும் அழியாது)",
    },
    "undone": {
        "hi": "हटा दी गई। {name} का अब {bal} बाकी है।", "en": "Undone. {name} now owes {bal}.",
        "ta": "நீக்கப்பட்டது. {name} மீதி {bal}.",
    },
    "undone_sale": {"hi": "हटा दी गई।", "en": "Undone.", "ta": "நீக்கப்பட்டது."},
    "nothing_to_undo": {
        "hi": "हटाने के लिए कोई एंट्री नहीं है।", "en": "There is no entry to undo.", "ta": "நீக்க எந்த பதிவும் இல்லை.",
    },
    "fix_confirm": {
        "hi": "पिछली एंट्री ({old}) हटाकर नई लिखूँ: {new}? ",
        "en": "Replace the last entry ({old}) with: {new}? ",
        "ta": "கடைசி பதிவை ({old}) நீக்கி புதிதாக எழுதவா: {new}? ",
    },
    "fix_need_field": {
        "hi": "पिछली एंट्री: {desc}। सही रकम या नाम बोलिए।",
        "en": "Last entry: {desc}. Say the correct amount or name.",
        "ta": "கடைசி பதிவு: {desc}. சரியான தொகை அல்லது பெயர் சொல்லுங்க.",
    },
    "fixed": {
        "hi": "बदल दिया। {name} का अब {bal} बाकी है।", "en": "Corrected. {name} now owes {bal}.",
        "ta": "திருத்தினேன். {name} மீதி {bal}.",
    },
    "query_customer": {
        "hi": "{name} का {bal} बाकी है।", "en": "{name} owes {bal}.", "ta": "{name} மீதி {bal}.",
    },
    "query_customer_adv": {
        "hi": "{name} का {adv} एडवांस जमा है।", "en": "{name} has {adv} in advance.", "ta": "{name} அட்வான்ஸ் {adv}.",
    },
    "query_customer_zero": {
        "hi": "{name} का हिसाब बराबर है, कुछ बाकी नहीं।", "en": "{name} owes nothing.",
        "ta": "{name} கணக்கு சரியாக உள்ளது, மீதி இல்லை.",
    },
    "query_total": {
        "hi": "कुल {total} उधार बाकी है, {n} ग्राहकों पर। सबसे ज़्यादा: {top}, {topbal}। आज {g} उधार दिया और {r} मिले।",
        "en": "Total {total} is due from {n} customers. Highest: {top}, {topbal}. Today you gave {g} on credit and received {r}.",
        "ta": "மொத்த கடன் {total}, {n} பேரிடம். அதிகம்: {top}, {topbal}. இன்று கடன் {g}, வந்தது {r}.",
    },
    "query_total_zero": {
        "hi": "किसी का कुछ बाकी नहीं है।", "en": "Nobody owes anything right now.", "ta": "யாருக்கும் மீதி இல்லை.",
    },
    "not_found": {
        "hi": "{name} नाम का कोई खाता नहीं मिला।", "en": "No account found for {name}.",
        "ta": "{name} பெயரில் கணக்கு இல்லை.",
    },
    "retry": {
        "hi": "आवाज़ साफ़ नहीं आई, दोबारा बोलिए।", "en": "I didn't catch that clearly. Please say it again.",
        "ta": "குரல் தெளிவாக இல்லை, மீண்டும் சொல்லுங்க.",
    },
    "give_up": {
        "hi": "माफ़ कीजिए, समझ नहीं आया। नीचे फ़ॉर्म में भर दीजिए।",
        "en": "Sorry, I couldn't understand. Please fill in the form below.",
        "ta": "மன்னிக்கவும், புரியவில்லை. கீழே உள்ள படிவத்தில் நிரப்புங்க.",
    },
    "cancelled": {"hi": "ठीक है, रद्द कर दिया। कुछ सेव नहीं हुआ।", "en": "Okay, cancelled. Nothing was saved.",
                  "ta": "சரி, ரத்து செய்தேன். எதுவும் சேமிக்கவில்லை."},
    "what_to_change": {
        "hi": "क्या बदलना है? नाम, रकम, या 'उधार'/'जमा' बोलिए।",
        "en": "What should I change? Say the name, the amount, or 'credit'/'paid'.",
        "ta": "என்ன மாற்றணும்? பெயர், தொகை, அல்லது 'கடன்'/'வரவு' சொல்லுங்க.",
    },
    "pending_first": {
        "hi": "पहले इस एंट्री के लिए 'हाँ' या 'नहीं' बोलिए: ", "en": "First, yes or no for this entry: ",
        "ta": "முதலில் இந்த பதிவுக்கு 'ஆமாம்' அல்லது 'இல்லை' சொல்லுங்க: ",
    },
    "remind_ready": {
        "hi": "{name} के लिए रिमाइंडर तैयार है ({bal} बाकी)। WhatsApp बटन दबाइए, मैसेज आप खुद भेजेंगे।",
        "en": "Reminder for {name} is ready ({bal} due). Tap the WhatsApp button; you send it yourself.",
        "ta": "{name} க்கு நினைவூட்டல் தயார் ({bal} மீதி). WhatsApp பொத்தானை அழுத்துங்க.",
    },
    "remind_nothing": {
        "hi": "{name} का कुछ बाकी नहीं, रिमाइंडर की ज़रूरत नहीं।", "en": "{name} owes nothing, so no reminder is needed.",
        "ta": "{name} க்கு மீதி இல்லை, நினைவூட்டல் தேவையில்லை.",
    },
    "remind_all": {
        "hi": "{n} ग्राहकों के रिमाइंडर तैयार हैं। 'याद दिलाओ' टैब खोलिए।",
        "en": "Reminders are ready for {n} customers. Open the Reminders tab.",
        "ta": "{n} பேருக்கு நினைவூட்டல் தயார். 'நினைவூட்டல்' பகுதியை திறங்க.",
    },
    "settle_confirm": {
        "hi": "{name} का पूरा {bal} चुकता — {bal} मिले? सही है?",
        "en": "{name} paid the full {bal}, settling the account? Correct?",
        "ta": "{name} முழு {bal} செலுத்தினாரா? கணக்கு சரியாகும். சரியா?",
    },
    "settle_zero": {
        "hi": "{name} का पहले से कुछ बाकी नहीं है।", "en": "{name} already owes nothing.",
        "ta": "{name} க்கு ஏற்கனவே மீதி இல்லை.",
    },
    "idle_yes": {
        "hi": "अभी कोई एंट्री बाकी नहीं। बोलिए, क्या लिखना है?", "en": "Nothing is waiting for a yes. What should I write?",
        "ta": "இப்போது எந்த பதிவும் காத்திருக்கவில்லை. என்ன எழுதணும்?",
    },
}


# Marathi and Bengali replies (same keys and placeholders as above)
_MR = {'confirm_credit_given': "{who} — {amount} उधार{item}. आधी {old} बाकी, आता {new} होईल. बरोबर आहे का? 'हो' म्हणा किंवा बदल सांगा.", 'confirm_credit_received': '{who} यांच्याकडून {amount} मिळाले. आधी {old} बाकी, आता {new} राहील. बरोबर आहे का?', 'confirm_sale': 'रोख विक्री: {amount}{item}. खात्यात काही बदल नाही. बरोबर आहे का?', 'new_account_note': ' (नवीन खाते{phone})', 'saved': 'जतन झाले. {name} यांचे आता {bal} बाकी आहे.', 'saved_advance': 'जतन झाले. {name} यांचे {adv} जमा आहेत.', 'saved_zero': 'जतन झाले. {name} यांचा हिशोब पूर्ण झाला.', 'saved_sale': 'जतन झाले.', 'ask_amount': '{who} यांच्यासाठी किती रुपये?', 'ask_amount_noname': 'किती रुपये?', 'ask_customer': 'कोणाच्या खात्यात लिहू? नाव सांगा.', 'ask_type': '{who}, {amount} — उधार दिले की पैसे मिळाले?', 'choose_customer': "या नावाची {n} खाती आहेत: {options}. कोणते? क्रमांक सांगा, किंवा 'नवीन' म्हणा.", 'ask_phone': "{name} हे नाव पहिल्यांदा आले आहे. त्यांचा मोबाइल नंबर सांगा किंवा टाइप करा, किंवा 'सोडा' म्हणा.", 'phone_invalid': "हा नंबर बरोबर वाटत नाही: {phone}. 6 ते 9 ने सुरू होणारे 10 अंक हवेत. पुन्हा सांगा किंवा 'सोडा'.", 'ask_nickname': "ओळखीसाठी एखादे नाव सांगा, जसे 'शिंपी' किंवा 'मंदिर गल्ली'. किंवा 'सोडा' म्हणा.", 'phone_duplicate': 'हा नंबर आधीच {other} यांच्या खात्यावर आहे ({bal} बाकी). हे तेच ग्राहक आहेत का?', 'overpay': '{name} यांचे फक्त {bal} बाकी आहे, पण {amount} मिळाले. वरचे {extra} आगाऊ म्हणून लिहू का?', 'overpay_declined': 'ठीक आहे, फक्त {bal} जमा होईल. ', 'undo_confirm': 'मागची नोंद: {desc}. ही काढू का? (उलटी नोंद लिहिली जाईल, जुनी नोंद पुसली जाणार नाही)', 'undone': 'नोंद काढली. {name} यांचे आता {bal} बाकी आहे.', 'undone_sale': 'नोंद काढली.', 'nothing_to_undo': 'काढण्यासाठी कोणतीही नोंद नाही.', 'fix_confirm': 'मागची नोंद ({old}) काढून नवीन लिहू का: {new}? ', 'fix_need_field': 'मागची नोंद: {desc}. बरोबर रक्कम किंवा नाव सांगा.', 'fixed': 'दुरुस्त झाले. {name} यांचे आता {bal} बाकी आहे.', 'query_customer': '{name} यांचे {bal} बाकी आहे.', 'query_customer_adv': '{name} यांचे {adv} जमा आहेत.', 'query_customer_zero': '{name} यांचा हिशोब पूर्ण आहे, काही बाकी नाही.', 'query_total': 'एकूण {total} उधार बाकी आहे, {n} ग्राहकांकडे. सर्वात जास्त: {top}, {topbal}. आज {g} उधार दिले आणि {r} मिळाले.', 'query_total_zero': 'कोणाचेही काही बाकी नाही.', 'not_found': '{name} नावाचे खाते सापडले नाही.', 'retry': 'आवाज स्पष्ट आला नाही, पुन्हा सांगा.', 'give_up': 'माफ करा, समजले नाही. खालच्या फॉर्ममध्ये भरा.', 'cancelled': 'ठीक आहे, रद्द केले. काहीही जतन झाले नाही.', 'what_to_change': "काय बदलायचे? नाव, रक्कम, किंवा 'उधार'/'जमा' सांगा.", 'pending_first': "आधी या नोंदीसाठी 'हो' किंवा 'नाही' सांगा: ", 'remind_ready': '{name} यांच्यासाठी आठवण तयार आहे ({bal} बाकी). WhatsApp बटण दाबा, संदेश तुम्ही स्वतः पाठवा.', 'remind_nothing': '{name} यांचे काही बाकी नाही, आठवणीची गरज नाही.', 'remind_all': "{n} ग्राहकांच्या आठवणी तयार आहेत. 'आठवण' टॅब उघडा.", 'settle_confirm': '{name} यांनी पूर्ण {bal} चुकते केले — {bal} मिळाले? बरोबर आहे का?', 'settle_zero': '{name} यांचे आधीच काही बाकी नाही.', 'idle_yes': 'आता कोणतीही नोंद थांबलेली नाही. सांगा, काय लिहायचे?'}
_BN = {'confirm_credit_given': "{who} — {amount} ধার{item}। আগে {old} বাকি ছিল, এখন {new} হবে। ঠিক আছে? 'হ্যাঁ' বলুন বা কী বদলাতে হবে বলুন।", 'confirm_credit_received': '{who}-এর কাছ থেকে {amount} পাওয়া গেল। আগে {old} বাকি ছিল, এখন {new} থাকবে। ঠিক আছে?', 'confirm_sale': 'নগদ বিক্রি: {amount}{item}। খাতায় কিছু বদলাবে না। ঠিক আছে?', 'new_account_note': ' (নতুন খাতা{phone})', 'saved': 'সেভ হয়েছে। {name}-এর এখন {bal} বাকি।', 'saved_advance': 'সেভ হয়েছে। {name}-এর {adv} জমা আছে।', 'saved_zero': 'সেভ হয়েছে। {name}-এর হিসাব মিটে গেছে।', 'saved_sale': 'সেভ হয়েছে।', 'ask_amount': '{who}-এর জন্য কত টাকা?', 'ask_amount_noname': 'কত টাকা?', 'ask_customer': 'কার খাতায় লিখব? নাম বলুন।', 'ask_type': '{who}, {amount} — ধার দিলেন, না টাকা পেলেন?', 'choose_customer': "এই নামে {n}টি খাতা আছে: {options}। কোনটা? নম্বর বলুন, বা 'নতুন' বলুন।", 'ask_phone': "{name} নামটি প্রথমবার এল। ওনার মোবাইল নম্বর বলুন বা টাইপ করুন, অথবা 'বাদ' বলুন।", 'phone_invalid': "এই নম্বরটা ঠিক মনে হচ্ছে না: {phone}। 6 থেকে 9 দিয়ে শুরু 10টি সংখ্যা চাই। আবার বলুন বা 'বাদ' বলুন।", 'ask_nickname': "চেনার জন্য একটা নাম বলুন, যেমন 'দর্জি' বা 'মন্দিরের গলি'। অথবা 'বাদ' বলুন।", 'phone_duplicate': 'এই নম্বরটা আগেই {other}-এর খাতায় আছে ({bal} বাকি)। ইনি কি একই খদ্দের?', 'overpay': '{name}-এর মাত্র {bal} বাকি, কিন্তু {amount} পাওয়া গেছে। বাড়তি {extra} অগ্রিম হিসেবে লিখব?', 'overpay_declined': 'ঠিক আছে, শুধু {bal} জমা হবে। ', 'undo_confirm': 'আগের এন্ট্রি: {desc}। এটা বাদ দেব? (উল্টো এন্ট্রি লেখা হবে, পুরনো রেকর্ড মুছবে না)', 'undone': 'বাদ দেওয়া হয়েছে। {name}-এর এখন {bal} বাকি।', 'undone_sale': 'বাদ দেওয়া হয়েছে।', 'nothing_to_undo': 'বাদ দেওয়ার মতো কোনো এন্ট্রি নেই।', 'fix_confirm': 'আগের এন্ট্রি ({old}) বাদ দিয়ে নতুন লিখব: {new}? ', 'fix_need_field': 'আগের এন্ট্রি: {desc}। সঠিক টাকা বা নাম বলুন।', 'fixed': 'ঠিক করা হয়েছে। {name}-এর এখন {bal} বাকি।', 'query_customer': '{name}-এর {bal} বাকি।', 'query_customer_adv': '{name}-এর {adv} জমা আছে।', 'query_customer_zero': '{name}-এর হিসাব মেটানো, কিছু বাকি নেই।', 'query_total': 'মোট {total} বাকি, {n} জন খদ্দেরের কাছে। সবচেয়ে বেশি: {top}, {topbal}। আজ {g} ধার দেওয়া হয়েছে আর {r} পাওয়া গেছে।', 'query_total_zero': 'কারও কিছু বাকি নেই।', 'not_found': '{name} নামে কোনো খাতা পাওয়া গেল না।', 'retry': 'আওয়াজ পরিষ্কার এল না, আবার বলুন।', 'give_up': 'দুঃখিত, বোঝা গেল না। নিচের ফর্মে লিখে দিন।', 'cancelled': 'ঠিক আছে, বাতিল করা হলো। কিছু সেভ হয়নি।', 'what_to_change': "কী বদলাতে হবে? নাম, টাকা, অথবা 'ধার'/'জমা' বলুন।", 'pending_first': "আগে এই এন্ট্রির জন্য 'হ্যাঁ' বা 'না' বলুন: ", 'remind_ready': '{name}-এর জন্য রিমাইন্ডার তৈরি ({bal} বাকি)। WhatsApp বোতাম টিপুন, মেসেজ আপনি নিজে পাঠাবেন।', 'remind_nothing': '{name}-এর কিছু বাকি নেই, রিমাইন্ডারের দরকার নেই।', 'remind_all': "{n} জন খদ্দেরের রিমাইন্ডার তৈরি। 'রিমাইন্ডার' ট্যাব খুলুন।", 'settle_confirm': '{name} পুরো {bal} শোধ করেছেন — {bal} পাওয়া গেছে? ঠিক আছে?', 'settle_zero': '{name}-এর আগে থেকেই কিছু বাকি নেই।', 'idle_yes': 'এখন কোনো এন্ট্রি অপেক্ষায় নেই। বলুন, কী লিখব?'}
for _k in T:
    T[_k]['mr'] = _MR[_k]
    T[_k]['bn'] = _BN[_k]

# Shop counter: bills, stock. Hindi and English are written out; Marathi falls back to Hindi,
# Tamil and Bengali to English, until native wording is added (see FALLBACK).
B = {
    "bill_added": {
        "hi": "जोड़ा: {lines}। अब तक कुल {total}। और कुछ? पूरा हो तो 'बस' बोलिए।",
        "en": "Added: {lines}. Total so far {total}. Anything else? Say 'done' when finished.",
    },
    "bill_added_short": {"hi": "जोड़ा: {lines}।", "en": "Added: {lines}."},
    "bill_ask_price": {"hi": "{item} — कितने रुपये?", "en": "{item} — how much?"},
    "bill_ask_qty": {"hi": "{item} — कितने {unit}?", "en": "{item} — how many {unit}?"},
    "bill_total_now": {
        "hi": "ठीक। अब तक कुल {total}। और कुछ? पूरा हो तो 'बस' बोलिए।",
        "en": "OK. Total so far {total}. Anything else? Say 'done' when finished.",
    },
    "bill_updated": {
        "hi": "बदला: {lines}। अब तक कुल {total}।", "en": "Updated: {lines}. Total so far {total}.",
    },
    "bill_short_warn": {
        "hi": " स्टॉक में {name} सिर्फ़ {left} था — स्टॉक अपडेट कर लीजिए।",
        "en": " Stock showed only {left} of {name} — please update the stock.",
    },
    "bill_unknown": {
        "hi": " '{seg}' समझ नहीं आया — दाम के साथ बोलिए, जैसे 'धनिया 20'।",
        "en": " Didn't catch '{seg}' — say it with a price, like 'coriander 20'.",
    },
    "bill_choose": {
        "hi": "कौन सा {cat}? {options}। नंबर या ब्रांड बोलिए।", "en": "Which {cat}? {options}. Say the number or brand.",
    },
    "bill_removed": {
        "hi": "{name} हटा दिया। अब कुल {total}।", "en": "Removed {name}. Total now {total}.",
    },
    "bill_empty": {
        "hi": "बिल अभी खाली है। सामान बोलिए, जैसे 'टाटा नमक 2 पैकेट'।",
        "en": "The bill is empty. Say an item, like 'Tata salt 2 packets'.",
    },
    "bill_help": {
        "hi": "बिल चालू है (कुल {total})। और सामान बोलिए, 'बस' बोलिए, या 'बिल रद्द'।",
        "en": "A bill is open (total {total}). Say more items, 'done', or 'cancel bill'.",
    },
    "bill_ask_pay": {
        "hi": "कुल {total}, {n} सामान। पैसे कैसे — नकद, UPI, या उधार (किसके खाते में)?",
        "en": "Total {total} for {n} items. How is it paid — cash, UPI, or udhaar (whose account)?",
    },
    "bill_ask_pay_cust": {
        "hi": "कुल {total}, {n} सामान। {name} के खाते में उधार लिखूँ? या नकद / UPI बोलिए।",
        "en": "Total {total} for {n} items. Put it on {name}'s account? Or say cash / UPI.",
    },
    "bill_ask_due_customer": {
        "hi": "{paid} मिले। बाकी {due} किसके खाते में लिखूँ? नाम बोलिए।",
        "en": "{paid} paid. Whose account gets the remaining {due}? Say the name.",
    },
    "bill_ask_customer": {
        "hi": "उधार किसके खाते में लिखूँ? नाम बोलिए।", "en": "Whose account should the udhaar go to? Say the name.",
    },
    "pay_cash": {"hi": "पूरा नकद", "en": "all cash"},
    "pay_upi": {"hi": "पूरा UPI से", "en": "all by UPI"},
    "pay_udhaar": {"hi": "पूरा {name} के खाते में उधार (बाकी {old} से {new})",
                   "en": "all on {name}'s account (balance {old} to {new})"},
    "pay_part": {"hi": "{paid} {method}, बाकी {due} {name} के खाते में (बाकी {old} से {new})",
                 "en": "{paid} by {method}, {due} on {name}'s account (balance {old} to {new})"},
    "method_cash": {"hi": "नकद", "en": "cash"},
    "method_upi": {"hi": "UPI", "en": "UPI"},
    "bill_confirm": {
        "hi": "बिल {total}: {pay}। सेव करूँ? 'हाँ' बोलिए।", "en": "Bill {total}: {pay}. Save it? Say yes.",
    },
    "bill_saved": {
        "hi": "बिल #{id} सेव हो गया, {total}। स्टॉक घटा दिया।", "en": "Bill #{id} saved, {total}. Stock reduced.",
    },
    "bill_saved_due": {
        "hi": " {name} का अब {bal} बाकी।", "en": " {name} now owes {bal}.",
    },
    "low_after": {
        "hi": " कम बचा: {names}।", "en": " Running low: {names}.",
    },
    "bill_cancelled": {
        "hi": "बिल रद्द। कुछ सेव नहीं हुआ।", "en": "Bill cancelled. Nothing was saved.",
    },
    "bill_change": {
        "hi": "क्या बदलना है? सामान, दाम या पेमेंट बोलिए।", "en": "What should change? Say an item, a price or the payment.",
    },
    "void_confirm": {
        "hi": "पिछला बिल #{id}: {total}, {n} सामान। पूरा बिल रद्द करूँ? सामान स्टॉक में वापस जाएगा, रिकॉर्ड मिटेगा नहीं।",
        "en": "Last bill #{id}: {total}, {n} items. Cancel the whole bill? Goods go back to stock; the record stays.",
    },
    "bill_voided": {
        "hi": "बिल #{id} रद्द हुआ, सामान स्टॉक में वापस।", "en": "Bill #{id} cancelled, goods back in stock.",
    },
    "stock_confirm": {
        "hi": "स्टॉक आया: {lines}। सही है?", "en": "Stock in: {lines}. Correct?",
    },
    "stock_saved": {
        "hi": "स्टॉक जुड़ गया। {lines}।", "en": "Stock updated. {lines}.",
    },
    "stock_need_qty": {
        "hi": "{name} कितना आया? जैसे '{name} 20 पैकेट आया'।", "en": "How much {name} came in? Like '{name} 20 packets arrived'.",
    },
    "stock_unknown": {
        "hi": "'{seg}' सामान की लिस्ट में नहीं है। 📦 स्टॉक टैब में 'नया सामान' से जोड़िए।",
        "en": "'{seg}' is not in your product list. Add it from the 📦 Stock tab with 'New product'.",
    },
    "stock_left": {"hi": "{name}: {qty} बचा है{low}।", "en": "{name}: {qty} left{low}."},
    "low_tag": {"hi": " (कम है, मँगा लीजिए)", "en": " (low, reorder)"},
    "low_stock": {"hi": "कम स्टॉक: {lines}।", "en": "Running low: {lines}."},
    "low_stock_none": {"hi": "सब सामान ठीक मात्रा में है, कुछ कम नहीं।", "en": "Nothing is running low."},
    "sales_today": {
        "hi": "आज {n} बिल, कुल बिक्री {total} — नकद {cash}, UPI {upi}, उधार {udhaar}।",
        "en": "Today {n} bills, sales {total} — cash {cash}, UPI {upi}, udhaar {udhaar}.",
    },
    "stock_note": {"hi": " स्टॉक: {name} {qty} बचा।", "en": " Stock: {qty} of {name} left."},
}
T.update(B)
T.update({
    "ask_receipt": {
        "hi": " {name} को WhatsApp पर रसीद भेजूँ?", "en": " Send {name} a receipt on WhatsApp?",
        "ta": " {name}-க்கு WhatsApp-ல் ரசீது அனுப்பவா?", "mr": " {name} ला WhatsApp वर पावती पाठवू?",
        "bn": " {name}-কে WhatsApp-এ রসিদ পাঠাব?",
    },
    "receipt_ready": {
        "hi": "रसीद तैयार है। WhatsApp बटन दबाकर भेजिए।", "en": "Receipt ready. Tap the WhatsApp button to send it.",
        "ta": "ரசீது தயார். WhatsApp பொத்தானை அழுத்தி அனுப்புங்கள்.", "mr": "पावती तयार आहे. WhatsApp बटण दाबून पाठवा.",
        "bn": "রসিদ তৈরি। WhatsApp বোতাম টিপে পাঠান।",
    },
    "receipt_skip": {"hi": "ठीक है।", "en": "OK.", "ta": "சரி.", "mr": "ठीक आहे.", "bn": "ঠিক আছে।"},
    "remind_prepared": {
        "hi": "{n} रिमाइंडर तैयार हैं, 'याद दिलाओ' टैब में। हर एक पर WhatsApp दबाकर भेजिए।",
        "en": "{n} reminders are ready in the Reminders tab. Tap WhatsApp on each to send.",
        "ta": "{n} நினைவூட்டல்கள் தயார், நினைவூட்டல் பகுதியில். ஒவ்வொன்றிலும் WhatsApp அழுத்தி அனுப்புங்கள்.",
        "mr": "{n} आठवणी तयार आहेत, 'आठवण' टॅबमध्ये. प्रत्येकावर WhatsApp दाबून पाठवा.",
        "bn": "{n}টি রিমাইন্ডার তৈরি, রিমাইন্ডার ট্যাবে। প্রতিটায় WhatsApp টিপে পাঠান।",
    },
    "self_ready": {
        "hi": "आज का हिसाब आपके WhatsApp के लिए तैयार है। बटन दबाकर भेजिए।",
        "en": "Today's hisaab is ready for your own WhatsApp. Tap the button to send.",
        "ta": "இன்றைய கணக்கு உங்கள் WhatsApp-க்கு தயார். பொத்தானை அழுத்தி அனுப்புங்கள்.",
        "mr": "आजचा हिशोब तुमच्या WhatsApp साठी तयार आहे. बटण दाबून पाठवा.",
        "bn": "আজকের হিসাব আপনার WhatsApp-এর জন্য তৈরি। বোতাম টিপে পাঠান।",
    },
    "answer_first": {
        "hi": "दुकान बंद से पहले यह एंट्री पूरी कीजिए — ", "en": "Before closing, finish this entry — ",
        "ta": "கடை மூடுவதற்கு முன் இந்தப் பதிவை முடியுங்கள் — ", "mr": "दुकान बंद करण्याआधी ही नोंद पूर्ण करा — ",
        "bn": "দোকান বন্ধের আগে এই এন্ট্রিটা শেষ করুন — ",
    },
    "same_or_new": {
        "hi": "{name} नाम का खाता पहले से है: {options}। वही हैं, या नई {new}? नंबर बोलिए या 'नया'।",
        "en": "There is already an account named {name}: {options}. Same person, or a new {new}? Say the number or 'new'.",
        "ta": "{name} என்ற பெயரில் ஏற்கனவே கணக்கு உள்ளது: {options}. அதே நபரா, அல்லது புதிய {new}? எண் அல்லது 'புது' சொல்லுங்கள்.",
        "mr": "{name} नावाचे खाते आधीच आहे: {options}. तेच आहेत, की नवीन {new}? क्रमांक किंवा 'नवीन' सांगा.",
        "bn": "{name} নামে আগে থেকেই খাতা আছে: {options}। একই মানুষ, না নতুন {new}? নম্বর বা 'নতুন' বলুন।",
    },
    "phone_confirm": {
        "hi": "{name} का नंबर {phone} लिखूँ?", "en": "Save {phone} as {name}'s number?",
        "ta": "{name}-இன் எண் {phone} என்று சேமிக்கவா?", "mr": "{name} यांचा नंबर {phone} लिहू?",
        "bn": "{name}-এর নম্বর {phone} লিখব?",
    },
    "phone_set": {
        "hi": "नंबर सेव हो गया: {name}, {phone}।", "en": "Number saved: {name}, {phone}.",
        "ta": "எண் சேமிக்கப்பட்டது: {name}, {phone}.", "mr": "नंबर जतन झाला: {name}, {phone}.",
        "bn": "নম্বর সেভ হয়েছে: {name}, {phone}।",
    },
    "phone_also_on": {
        "hi": " ध्यान दें: यही नंबर {other} के खाते में भी है।", "en": " Note: {other} has the same number.",
        "ta": " கவனிக்க: இதே எண் {other} கணக்கிலும் உள்ளது.", "mr": " लक्षात घ्या: हाच नंबर {other} यांच्या खात्यावरही आहे.",
        "bn": " খেয়াল করুন: একই নম্বর {other}-এর খাতাতেও আছে।",
    },
    "phone_which": {
        "hi": "इस नाम के {n} खाते हैं। पहचान के साथ बोलिए, जैसे '{example} का नंबर…'।",
        "en": "There are {n} accounts with this name. Say it with the landmark, like '{example} ka number…'.",
        "ta": "இந்தப் பெயரில் {n} கணக்குகள் உள்ளன. அடையாளத்துடன் சொல்லுங்கள், உதா: '{example} எண்…'.",
        "mr": "या नावाची {n} खाती आहेत. ओळखीसह सांगा, जसे '{example} चा नंबर…'.",
        "bn": "এই নামে {n}টি খাতা আছে। পরিচয় সহ বলুন, যেমন '{example}-এর নম্বর…'।",
    },
})
FALLBACK = {"mr": "hi", "ta": "en", "bn": "en", "hi": "en", "en": "hi"}

TYPE_WORD = {
    "credit_given": {"hi": "उधार", "en": "credit", "ta": "கடன்", "mr": "उधार", "bn": "ধার"},
    "credit_received": {"hi": "जमा", "en": "payment", "ta": "வரவு", "mr": "जमा", "bn": "জমা"},
    "sale": {"hi": "नकद बिक्री", "en": "cash sale", "ta": "ரொக்க விற்பனை", "mr": "रोख विक्री", "bn": "নগদ বিক্রি"},
    "reversal": {"hi": "उलटी एंट्री", "en": "reversal", "ta": "எதிர் பதிவு", "mr": "उलटी नोंद", "bn": "উল্টো এন্ট্রি"},
}
UNIT_WORD = {
    "kg": {"hi": "किलो", "en": "kg", "ta": "கிலோ", "mr": "किलो", "bn": "কেজি"}, "g": {"hi": "ग्राम", "en": "g", "ta": "கிராம்", "mr": "ग्रॅम", "bn": "গ্রাম"},
    "l": {"hi": "लीटर", "en": "litre", "ta": "லிட்டர்", "mr": "लिटर", "bn": "লিটার"}, "ml": {"hi": "ml", "en": "ml", "ta": "ml", "mr": "ml", "bn": "ml"},
    "packet": {"hi": "पैकेट", "en": "packet", "ta": "பாக்கெட்", "mr": "पाकीट", "bn": "প্যাকেট"}, "dozen": {"hi": "दर्जन", "en": "dozen", "ta": "டஜன்", "mr": "डझन", "bn": "ডজন"},
    "piece": {"hi": "पीस", "en": "pcs", "ta": "பீஸ்", "mr": "नग", "bn": "পিস"}, "bottle": {"hi": "बोतल", "en": "bottle", "ta": "பாட்டில்", "mr": "बाटली", "bn": "বোতল"},
    "bori": {"hi": "बोरी", "en": "bag", "ta": "மூட்டை", "mr": "पोते", "bn": "বস্তা"},
}
RUPEE_WORD = {"hi": "रुपये", "en": "rupees", "ta": "ரூபாய்", "mr": "रुपये", "bn": "টাকা"}


LANGS = ("hi", "en", "ta", "mr", "bn")


class Money(float):
    """Marks a context value as money so it is formatted per language and per mode."""


def _indian(n: float) -> str:
    neg = n < 0
    n = abs(n)
    whole = int(n)
    frac = round(n - whole, 2)
    s = str(whole)
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        s = ",".join(parts + [tail])
    if frac:
        s += f"{frac:.2f}"[1:]
    return ("-" if neg else "") + s


ADVANCE_WORD = {"hi": "एडवांस", "en": "advance", "ta": "அட்வான்ஸ்", "mr": "आगाऊ", "bn": "অগ্রিম"}


def money(v: float, lang: str, speak: bool = False) -> str:
    """Negative balances are advances paid by the customer."""
    tail = f" {ADVANCE_WORD.get(lang, 'advance')}" if v < 0 else ""
    if speak:
        num = f"{abs(v):.2f}".rstrip("0").rstrip(".")
        return f"{num} {RUPEE_WORD.get(lang, 'rupees')}{tail}"
    return "₹" + _indian(abs(v)) + tail


def qty_text(q: float | None, unit: str | None, lang: str) -> str:
    if q is None:
        return ""
    num = f"{q:g}"
    return f"{num} {UNIT_WORD.get(unit or '', {}).get(lang, unit or '')}".strip()


def item_part(item: str | None, q: float | None, unit: str | None, lang: str) -> str:
    bits = " ".join(b for b in (qty_text(q, unit, lang), item or "") if b)
    return f", {bits}" if bits else ""


def render(key: str, lang: str, **ctx) -> dict:
    lang = lang if lang in LANGS else "hi"
    if lang not in T[key]:
        lang = FALLBACK[lang]     # say it in a language we have words for, and tell TTS which one
    tpl = T[key][lang]
    disp = {k: (money(v, lang) if isinstance(v, Money) else v) for k, v in ctx.items()}
    spk = {k: (money(v, lang, speak=True) if isinstance(v, Money) else v) for k, v in ctx.items()}
    return {"text": tpl.format(**disp), "speak": tpl.format(**spk), "lang": lang}


def join(a: dict, b: dict) -> dict:
    return {"text": a["text"] + b["text"], "speak": a["speak"] + " " + b["speak"], "lang": b["lang"]}


def describe_entry(e: dict, lang: str, speak: bool = False) -> str:
    who = e.get("customer_name") or ""
    if e.get("customer_nickname"):
        who += f" ({e['customer_nickname']})"
    amt = money(e["amount"], lang, speak)
    typ = TYPE_WORD.get(e["type"], {}).get(lang, e["type"])
    extra = item_part(e.get("item"), e.get("quantity"), e.get("unit"), lang)
    return f"{who + ' — ' if who else ''}{amt} {typ}{extra}"
