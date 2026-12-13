"""Everything the app says, in Hindi, English and Tamil.

Replies are templates, not LLM output: money read back to a shopkeeper must be
exactly what will be saved. Each reply has a display text (₹1,200) and a spoken
text ("1200 रुपये") for TTS. Wording is gender-neutral and uses the respectful
"aap" form; it never guesses gender from a name.
"""
from __future__ import annotations

import re
from .textnorm import latin_display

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
        "en": "{name} is not in your accounts yet. Say or type their mobile number, or say 'skip'.",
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
        "hi": "माफ़ कीजिए, समझ नहीं आया। एक बार फिर बोलिए, या नीचे लिख दीजिए।",
        "en": "Sorry, I didn't get that. Please say it once more, or type it below.",
        "ta": "மன்னிக்கவும், புரியவில்லை. இன்னொரு முறை சொல்லுங்க, அல்லது கீழே எழுதுங்க.",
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
        "hi": "{n} ग्राहकों के रिमाइंडर तैयार हैं। स्क्रीन पर देखिए और WhatsApp से भेजिए।",
        "en": "Reminders are ready for {n} customers. They are on the screen; send them on WhatsApp.",
        "ta": "{n} பேருக்கு நினைவூட்டல் தயார். திரையில் பார்த்து WhatsApp-ல் அனுப்புங்க.",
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
_MR = {'confirm_credit_given': "{who} — {amount} उधार{item}. आधी {old} बाकी, आता {new} होईल. बरोबर आहे का? 'हो' म्हणा किंवा बदल सांगा.", 'confirm_credit_received': '{who} यांच्याकडून {amount} मिळाले. आधी {old} बाकी, आता {new} राहील. बरोबर आहे का?', 'confirm_sale': 'रोख विक्री: {amount}{item}. खात्यात काही बदल नाही. बरोबर आहे का?', 'new_account_note': ' (नवीन खाते{phone})', 'saved': 'जतन झाले. {name} यांचे आता {bal} बाकी आहे.', 'saved_advance': 'जतन झाले. {name} यांचे {adv} जमा आहेत.', 'saved_zero': 'जतन झाले. {name} यांचा हिशोब पूर्ण झाला.', 'saved_sale': 'जतन झाले.', 'ask_amount': '{who} यांच्यासाठी किती रुपये?', 'ask_amount_noname': 'किती रुपये?', 'ask_customer': 'कोणाच्या खात्यात लिहू? नाव सांगा.', 'ask_type': '{who}, {amount} — उधार दिले की पैसे मिळाले?', 'choose_customer': "या नावाची {n} खाती आहेत: {options}. कोणते? क्रमांक सांगा, किंवा 'नवीन' म्हणा.", 'ask_phone': "{name} हे नाव पहिल्यांदा आले आहे. त्यांचा मोबाइल नंबर सांगा किंवा टाइप करा, किंवा 'सोडा' म्हणा.", 'phone_invalid': "हा नंबर बरोबर वाटत नाही: {phone}. 6 ते 9 ने सुरू होणारे 10 अंक हवेत. पुन्हा सांगा किंवा 'सोडा'.", 'ask_nickname': "ओळखीसाठी एखादे नाव सांगा, जसे 'शिंपी' किंवा 'मंदिर गल्ली'. किंवा 'सोडा' म्हणा.", 'phone_duplicate': 'हा नंबर आधीच {other} यांच्या खात्यावर आहे ({bal} बाकी). हे तेच ग्राहक आहेत का?', 'overpay': '{name} यांचे फक्त {bal} बाकी आहे, पण {amount} मिळाले. वरचे {extra} आगाऊ म्हणून लिहू का?', 'overpay_declined': 'ठीक आहे, फक्त {bal} जमा होईल. ', 'undo_confirm': 'मागची नोंद: {desc}. ही काढू का? (उलटी नोंद लिहिली जाईल, जुनी नोंद पुसली जाणार नाही)', 'undone': 'नोंद काढली. {name} यांचे आता {bal} बाकी आहे.', 'undone_sale': 'नोंद काढली.', 'nothing_to_undo': 'काढण्यासाठी कोणतीही नोंद नाही.', 'fix_confirm': 'मागची नोंद ({old}) काढून नवीन लिहू का: {new}? ', 'fix_need_field': 'मागची नोंद: {desc}. बरोबर रक्कम किंवा नाव सांगा.', 'fixed': 'दुरुस्त झाले. {name} यांचे आता {bal} बाकी आहे.', 'query_customer': '{name} यांचे {bal} बाकी आहे.', 'query_customer_adv': '{name} यांचे {adv} जमा आहेत.', 'query_customer_zero': '{name} यांचा हिशोब पूर्ण आहे, काही बाकी नाही.', 'query_total': 'एकूण {total} उधार बाकी आहे, {n} ग्राहकांकडे. सर्वात जास्त: {top}, {topbal}. आज {g} उधार दिले आणि {r} मिळाले.', 'query_total_zero': 'कोणाचेही काही बाकी नाही.', 'not_found': '{name} नावाचे खाते सापडले नाही.', 'retry': 'आवाज स्पष्ट आला नाही, पुन्हा सांगा.', 'give_up': 'माफ करा, समजले नाही. पुन्हा एकदा बोला, किंवा खाली लिहा.', 'cancelled': 'ठीक आहे, रद्द केले. काहीही जतन झाले नाही.', 'what_to_change': "काय बदलायचे? नाव, रक्कम, किंवा 'उधार'/'जमा' सांगा.", 'pending_first': "आधी या नोंदीसाठी 'हो' किंवा 'नाही' सांगा: ", 'remind_ready': '{name} यांच्यासाठी आठवण तयार आहे ({bal} बाकी). WhatsApp बटण दाबा, संदेश तुम्ही स्वतः पाठवा.', 'remind_nothing': '{name} यांचे काही बाकी नाही, आठवणीची गरज नाही.', 'remind_all': "{n} ग्राहकांच्या आठवणी तयार आहेत. स्क्रीनवर पाहा आणि WhatsApp वर पाठवा.", 'settle_confirm': '{name} यांनी पूर्ण {bal} चुकते केले — {bal} मिळाले? बरोबर आहे का?', 'settle_zero': '{name} यांचे आधीच काही बाकी नाही.', 'idle_yes': 'आता कोणतीही नोंद थांबलेली नाही. सांगा, काय लिहायचे?'}
_BN = {'confirm_credit_given': "{who} — {amount} ধার{item}। আগে {old} বাকি ছিল, এখন {new} হবে। ঠিক আছে? 'হ্যাঁ' বলুন বা কী বদলাতে হবে বলুন।", 'confirm_credit_received': '{who}-এর কাছ থেকে {amount} পাওয়া গেল। আগে {old} বাকি ছিল, এখন {new} থাকবে। ঠিক আছে?', 'confirm_sale': 'নগদ বিক্রি: {amount}{item}। খাতায় কিছু বদলাবে না। ঠিক আছে?', 'new_account_note': ' (নতুন খাতা{phone})', 'saved': 'সেভ হয়েছে। {name}-এর এখন {bal} বাকি।', 'saved_advance': 'সেভ হয়েছে। {name}-এর {adv} জমা আছে।', 'saved_zero': 'সেভ হয়েছে। {name}-এর হিসাব মিটে গেছে।', 'saved_sale': 'সেভ হয়েছে।', 'ask_amount': '{who}-এর জন্য কত টাকা?', 'ask_amount_noname': 'কত টাকা?', 'ask_customer': 'কার খাতায় লিখব? নাম বলুন।', 'ask_type': '{who}, {amount} — ধার দিলেন, না টাকা পেলেন?', 'choose_customer': "এই নামে {n}টি খাতা আছে: {options}। কোনটা? নম্বর বলুন, বা 'নতুন' বলুন।", 'ask_phone': "{name} নামটি প্রথমবার এল। ওনার মোবাইল নম্বর বলুন বা টাইপ করুন, অথবা 'বাদ' বলুন।", 'phone_invalid': "এই নম্বরটা ঠিক মনে হচ্ছে না: {phone}। 6 থেকে 9 দিয়ে শুরু 10টি সংখ্যা চাই। আবার বলুন বা 'বাদ' বলুন।", 'ask_nickname': "চেনার জন্য একটা নাম বলুন, যেমন 'দর্জি' বা 'মন্দিরের গলি'। অথবা 'বাদ' বলুন।", 'phone_duplicate': 'এই নম্বরটা আগেই {other}-এর খাতায় আছে ({bal} বাকি)। ইনি কি একই খদ্দের?', 'overpay': '{name}-এর মাত্র {bal} বাকি, কিন্তু {amount} পাওয়া গেছে। বাড়তি {extra} অগ্রিম হিসেবে লিখব?', 'overpay_declined': 'ঠিক আছে, শুধু {bal} জমা হবে। ', 'undo_confirm': 'আগের এন্ট্রি: {desc}। এটা বাদ দেব? (উল্টো এন্ট্রি লেখা হবে, পুরনো রেকর্ড মুছবে না)', 'undone': 'বাদ দেওয়া হয়েছে। {name}-এর এখন {bal} বাকি।', 'undone_sale': 'বাদ দেওয়া হয়েছে।', 'nothing_to_undo': 'বাদ দেওয়ার মতো কোনো এন্ট্রি নেই।', 'fix_confirm': 'আগের এন্ট্রি ({old}) বাদ দিয়ে নতুন লিখব: {new}? ', 'fix_need_field': 'আগের এন্ট্রি: {desc}। সঠিক টাকা বা নাম বলুন।', 'fixed': 'ঠিক করা হয়েছে। {name}-এর এখন {bal} বাকি।', 'query_customer': '{name}-এর {bal} বাকি।', 'query_customer_adv': '{name}-এর {adv} জমা আছে।', 'query_customer_zero': '{name}-এর হিসাব মেটানো, কিছু বাকি নেই।', 'query_total': 'মোট {total} বাকি, {n} জন খদ্দেরের কাছে। সবচেয়ে বেশি: {top}, {topbal}। আজ {g} ধার দেওয়া হয়েছে আর {r} পাওয়া গেছে।', 'query_total_zero': 'কারও কিছু বাকি নেই।', 'not_found': '{name} নামে কোনো খাতা পাওয়া গেল না।', 'retry': 'আওয়াজ পরিষ্কার এল না, আবার বলুন।', 'give_up': 'দুঃখিত, বোঝা গেল না। আরেকবার বলুন, বা নিচে লিখে দিন।', 'cancelled': 'ঠিক আছে, বাতিল করা হলো। কিছু সেভ হয়নি।', 'what_to_change': "কী বদলাতে হবে? নাম, টাকা, অথবা 'ধার'/'জমা' বলুন।", 'pending_first': "আগে এই এন্ট্রির জন্য 'হ্যাঁ' বা 'না' বলুন: ", 'remind_ready': '{name}-এর জন্য রিমাইন্ডার তৈরি ({bal} বাকি)। WhatsApp বোতাম টিপুন, মেসেজ আপনি নিজে পাঠাবেন।', 'remind_nothing': '{name}-এর কিছু বাকি নেই, রিমাইন্ডারের দরকার নেই।', 'remind_all': "{n} জন খদ্দেরের রিমাইন্ডার তৈরি। স্ক্রিনে দেখে WhatsApp-এ পাঠান।", 'settle_confirm': '{name} পুরো {bal} শোধ করেছেন — {bal} পাওয়া গেছে? ঠিক আছে?', 'settle_zero': '{name}-এর আগে থেকেই কিছু বাকি নেই।', 'idle_yes': 'এখন কোনো এন্ট্রি অপেক্ষায় নেই। বলুন, কী লিখব?'}
for _k in T:
    T[_k]['mr'] = _MR[_k]
    T[_k]['bn'] = _BN[_k]

# moving around by voice
T["nav_tab_stock"] = {"hi": "यह रहा स्टॉक।", "en": "Here's your stock.", "ta": "இதோ ஸ்டாக்.", "mr": "हा घ्या स्टॉक.", "bn": "এই যে স্টক।"}
T["nav_tab_supplier"] = {"hi": "यह रहे सप्लायर।", "en": "Here are your suppliers.", "ta": "இதோ சப்ளையர்கள்.",
                         "mr": "हे घ्या सप्लायर.", "bn": "এই যে সাপ্লায়াররা।"}
T["nav_tab_bahi"] = {"hi": "यह रही बही, सारी एंट्री।", "en": "Here's the ledger, every entry.", "ta": "இதோ எல்லா பதிவுகளும்.",
                     "mr": "ही घ्या वही, सगळ्या नोंदी.", "bn": "এই যে বহি, সব এন্ট্রি।"}
T["nav_tab_khata"] = {"hi": "यह रहे सारे ग्राहकों के खाते।", "en": "Here are all your customers.",
                      "ta": "இதோ எல்லா வாடிக்கையாளர்களும்.", "mr": "हे घ्या सगळ्या ग्राहकांचे खाते.", "bn": "এই যে সব খদ্দেরের খাতা।"}
T["nav_tab_talk"] = {"hi": "होम पेज। बोलिए, क्या लिखना है?", "en": "Home page. Go ahead, what should I write?",
                     "ta": "முகப்பு. சொல்லுங்க, என்ன எழுதணும்?", "mr": "होम पेज. बोला, काय लिहायचे?",
                     "bn": "হোম পেজ। বলুন, কী লিখব?"}
T["nav_settings"] = {"hi": "सेटिंग खोल दी।", "en": "Settings are open.", "ta": "செட்டிங் திறந்தது.", "mr": "सेटिंग उघडली.",
                     "bn": "সেটিং খুলে দিলাম।"}
T["nav_customer"] = {"hi": "{name} का खाता खोल दिया।", "en": "Here's {name}'s account.", "ta": "{name} கணக்கு திறந்தது.",
                     "mr": "{name} यांचे खाते उघडले.", "bn": "{name}-এর খাতা খুলে দিলাম।"}
T["nav_which"] = {"hi": "किसका खाता खोलूँ? नाम बोलिए।", "en": "Whose account should I open? Say the name.",
                  "ta": "யாருடைய கணக்கு? பெயர் சொல்லுங்க.", "mr": "कोणाचे खाते उघडू? नाव सांगा.", "bn": "কার খাতা খুলব? নাম বলুন।"}
T["help_list"] = {
    "hi": "मैं आपकी बही हूँ, बस बोलिए: 'रमेश को 50 उधार', 'अनूप ने 100 दिए', 'रमेश का कितना बाकी', "
          "'सबको याद दिलाओ', '2 मैगी 28 रुपये' (बिल), 'शर्मा से 12 मैगी आए', 'स्टॉक दिखाओ', 'दुकान बंद'।",
    "en": "I'm your ledger, just talk: 'Ramesh 50 on credit', 'Anup paid 100', 'how much does Ramesh owe', "
          "'send reminders', '2 Maggi 28 rupees' (a bill), 'Sharma sent 12 Maggi', 'show stock', 'close the shop'.",
    "ta": "நான் உங்கள் கணக்கு புத்தகம், பேசுங்க: 'ரமேஷ் 50 கடன்', 'அனுப் 100 கொடுத்தார்', 'ரமேஷ் எவ்வளவு பாக்கி', "
          "'ஸ்டாக் காட்டு', 'கடை மூடு'.",
    "mr": "मी तुमची वही आहे, फक्त बोला: 'रमेशला 50 उधार', 'अनूपने 100 दिले', 'रमेशचे किती बाकी', 'आठवण करा', "
          "'2 मॅगी 28 रुपये' (बिल), 'शर्माकडून 12 मॅगी आल्या', 'स्टॉक दाखवा', 'दुकान बंद'.",
    "bn": "আমি আপনার খাতা, শুধু বলুন: 'রমেশকে 50 টাকা ধার', 'অনুপ 100 দিল', 'রমেশের কত বাকি', 'স্টক দেখাও', 'দোকান বন্ধ'।",
}

# "Ramesh ko hisaab link bhejo": the customer's page opens with the send button ready (WhatsApp needs a tap)
T["hisaab_link_ready"] = {
    "hi": "{name} का हिसाब लिंक तैयार है। 'हिसाब लिंक भेजें' बटन दबाइए, WhatsApp खुल जाएगा।",
    "en": "{name}'s account link is ready. Tap 'Send account link' and WhatsApp opens.",
    "ta": "{name} கணக்கு லிங்க் தயார். 'கணக்கு இணைப்பை அனுப்பு' பொத்தானை அழுத்துங்க, WhatsApp திறக்கும்.",
    "mr": "{name} यांची हिशोब लिंक तयार आहे. 'हिशोब लिंक पाठवा' बटण दाबा, WhatsApp उघडेल.",
    "bn": "{name}-এর হিসাবের লিংক তৈরি। 'হিসাব লিংক পাঠান' বোতাম টিপুন, WhatsApp খুলবে।",
}

# Unusual-amount guard (app/guard.py): one extra line before the read-back, in all five languages.
T.update({
    "guard_cust_high": {
        "hi": "ध्यान दें: {name} का आम {kind} {lo} से {hi} होता है। {amount} ही है न? ",
        "en": "Check: {name}'s usual {kind} is {lo} to {hi}. Is it really {amount}? ",
        "ta": "கவனிக்கவும்: {name} வழக்கமான {kind} {lo} முதல் {hi} வரை. {amount} தானா? ",
        "mr": "लक्ष द्या: {name} यांचे नेहमीचे {kind} {lo} ते {hi} असते. {amount} च आहे ना? ",
        "bn": "খেয়াল করুন: {name}-এর সাধারণ {kind} {lo} থেকে {hi}। সত্যিই {amount}? ",
    },
    "guard_cust_low": {
        "hi": "ध्यान दें: {name} का आम {kind} {lo} से {hi} होता है। सिर्फ़ {amount} ही है न? ",
        "en": "Check: {name}'s usual {kind} is {lo} to {hi}. Only {amount}? ",
        "ta": "கவனிக்கவும்: {name} வழக்கமான {kind} {lo} முதல் {hi} வரை. {amount} மட்டும் தானா? ",
        "mr": "लक्ष द्या: {name} यांचे नेहमीचे {kind} {lo} ते {hi} असते. फक्त {amount} च आहे ना? ",
        "bn": "খেয়াল করুন: {name}-এর সাধারণ {kind} {lo} থেকে {hi}। মাত্র {amount}? ",
    },
    "guard_shop_high": {
        "hi": "ध्यान दें: आपकी दुकान में आम {kind} {lo} से {hi} होता है। {amount} ही है न? ",
        "en": "Check: the usual {kind} in your shop is {lo} to {hi}. Is it really {amount}? ",
        "ta": "கவனிக்கவும்: உங்க கடையில் வழக்கமான {kind} {lo} முதல் {hi} வரை. {amount} தானா? ",
        "mr": "लक्ष द्या: तुमच्या दुकानात नेहमीचे {kind} {lo} ते {hi} असते. {amount} च आहे ना? ",
        "bn": "খেয়াল করুন: আপনার দোকানে সাধারণ {kind} {lo} থেকে {hi}। সত্যিই {amount}? ",
    },
    "guard_default": {
        "hi": "ध्यान दें: {amount} बड़ी रकम है। ठीक सुना? ",
        "en": "Check: {amount} is a large amount. Did I hear it right? ",
        "ta": "கவனிக்கவும்: {amount} பெரிய தொகை. சரியா கேட்டேனா? ",
        "mr": "लक्ष द्या: {amount} ही मोठी रक्कम आहे. बरोबर ऐकले का? ",
        "bn": "খেয়াল করুন: {amount} বড় অঙ্ক। ঠিক শুনেছি তো? ",
    },
})

# Vaada: promises to pay (app/vaada.py). All five languages.
T.update({
    "vaada_confirm": {
        "hi": "{name} का वादा: {date} तक {amount} देंगे। {extra}लिख लूँ?",
        "en": "{name}'s promise: {amount} by {date}. {extra}Shall I note it?",
        "ta": "{name} வாக்குறுதி: {date} க்குள் {amount} தருவார். {extra}எழுதட்டுமா?",
        "mr": "{name} यांचे वचन: {date} पर्यंत {amount} देतील. {extra}लिहू का?",
        "bn": "{name}-এর কথা: {date}-এর মধ্যে {amount} দেবেন। {extra}লিখে রাখব?",
    },
    "vaada_replaces": {
        "hi": "पुराना वादा ({date}, {amount}) इससे बदल जाएगा। ", "en": "This replaces the earlier promise ({date}, {amount}). ",
        "ta": "முந்தைய வாக்குறுதி ({date}, {amount}) இதனால் மாறும். ", "mr": "आधीचे वचन ({date}, {amount}) बदलेल. ",
        "bn": "আগের কথা ({date}, {amount}) এতে বদলে যাবে। ",
    },
    "vaada_record": {
        "hi": "पिछले {total} में से {kept} वादे निभाए। ", "en": "Kept {kept} of {total} past promises. ",
        "ta": "முந்தைய {total} இல் {kept} வாக்குறுதிகளை காப்பாற்றினார். ", "mr": "मागील {total} पैकी {kept} वचने पाळली. ",
        "bn": "আগের {total}টির মধ্যে {kept}টি কথা রেখেছেন। ",
    },
    "vaada_capped": {
        "hi": "बाकी सिर्फ़ {bal} है। ", "en": "Only {bal} is due. ", "ta": "மீதி {bal} மட்டுமே. ",
        "mr": "बाकी फक्त {bal} आहे. ", "bn": "বাকি মাত্র {bal}। ",
    },
    "vaada_saved": {
        "hi": "वादा लिख लिया: {name}, {date} तक {amount}। उस दिन 'याद दिलाओ' में दिखेगा।",
        "en": "Promise noted: {name}, {amount} by {date}. It will show in Reminders that day.",
        "ta": "வாக்குறுதி எழுதினேன்: {name}, {date} க்குள் {amount}. அன்று நினைவூட்டலில் தெரியும்.",
        "mr": "वचन लिहिले: {name}, {date} पर्यंत {amount}. त्या दिवशी 'आठवण' मध्ये दिसेल.",
        "bn": "কথা লিখে রাখলাম: {name}, {date}-এর মধ্যে {amount}। সেদিন রিমাইন্ডারে দেখাবে।",
    },
    "vaada_ask_date": {
        "hi": "{name} कब तक देंगे? जैसे '15 तारीख', 'अगले सोमवार' या 'कल'।",
        "en": "By when will {name} pay? Like '15th', 'next Monday' or 'tomorrow'.",
        "ta": "{name} எப்போது தருவார்? '15 ஆம் தேதி', 'அடுத்த திங்கள்' அல்லது 'நாளை' போல.",
        "mr": "{name} कधीपर्यंत देतील? जसे '15 तारीख', 'पुढच्या सोमवारी' किंवा 'उद्या'.",
        "bn": "{name} কবে দেবেন? যেমন '15 তারিখ', 'আগামী সোমবার' বা 'কাল'।",
    },
    "vaada_ask_customer": {
        "hi": "किसका वादा? नाम बोलिए।", "en": "Whose promise? Say the name.", "ta": "யாருடைய வாக்குறுதி? பெயர் சொல்லுங்க.",
        "mr": "कोणाचे वचन? नाव सांगा.", "bn": "কার কথা? নাম বলুন।",
    },
    "vaada_no_due": {
        "hi": "{name} का कुछ बाकी नहीं है, वादे की ज़रूरत नहीं।", "en": "{name} owes nothing, so there is nothing to promise.",
        "ta": "{name} க்கு மீதி இல்லை, வாக்குறுதி தேவையில்லை.", "mr": "{name} यांचे काही बाकी नाही, वचनाची गरज नाही.",
        "bn": "{name}-এর কিছু বাকি নেই, কথার দরকার নেই।",
    },
    "vaada_what_change": {
        "hi": "क्या बदलूँ? तारीख या रकम बोलिए।", "en": "What should change? Say the date or the amount.",
        "ta": "என்ன மாற்றணும்? தேதி அல்லது தொகை சொல்லுங்க.", "mr": "काय बदलू? तारीख किंवा रक्कम सांगा.",
        "bn": "কী বদলাব? তারিখ বা টাকা বলুন।",
    },
    "vaada_give_up": {
        "hi": "समझ नहीं आया। फिर से पूरा बोलिए, जैसे 'रमेश 15 तारीख को देंगे'।",
        "en": "Sorry, I didn't get that. Say it again in full, like 'Ramesh will pay on the 15th'.",
        "ta": "புரியவில்லை. முழுதாக மீண்டும் சொல்லுங்க, 'ரமேஷ் 15 ஆம் தேதி தருவார்' போல.",
        "mr": "समजले नाही. पुन्हा पूर्ण सांगा, जसे 'रमेश 15 तारखेला देईल'.",
        "bn": "বোঝা গেল না। আবার পুরোটা বলুন, যেমন 'রমেশ 15 তারিখে দেবে'।",
    },
    "vaada_cust_open": {
        "hi": "{name} का वादा: {date} तक {amount}{paid}। {record}", "en": "{name} promised {amount} by {date}{paid}. {record}",
        "ta": "{name} வாக்குறுதி: {date} க்குள் {amount}{paid}. {record}", "mr": "{name} यांचे वचन: {date} पर्यंत {amount}{paid}. {record}",
        "bn": "{name}-এর কথা: {date}-এর মধ্যে {amount}{paid}। {record}",
    },
    "vaada_cust_today": {
        "hi": "{name} का वादा आज है: {amount}{paid}। {record}", "en": "{name}'s promise is due today: {amount}{paid}. {record}",
        "ta": "{name} வாக்குறுதி இன்று: {amount}{paid}. {record}", "mr": "{name} यांचे वचन आज आहे: {amount}{paid}. {record}",
        "bn": "{name}-এর কথা আজ: {amount}{paid}। {record}",
    },
    "vaada_cust_missed": {
        "hi": "{name} का वादा टूटा: {date} तक {amount} देने थे{paid}। {record}",
        "en": "{name} missed a promise: {amount} was due by {date}{paid}. {record}",
        "ta": "{name} வாக்குறுதி தவறியது: {date} க்குள் {amount} தர வேண்டியது{paid}. {record}",
        "mr": "{name} यांचे वचन मोडले: {date} पर्यंत {amount} द्यायचे होते{paid}. {record}",
        "bn": "{name}-এর কথা ভেঙেছে: {date}-এর মধ্যে {amount} দেওয়ার কথা ছিল{paid}। {record}",
    },
    "vaada_cust_none": {
        "hi": "{name} का अभी कोई वादा नहीं है। {record}लिखने के लिए बोलिए, जैसे '{first} 15 तारीख को देंगे'।",
        "en": "{name} has no promise right now. {record}To add one, say something like '{first} will pay on the 15th'.",
        "ta": "{name} க்கு இப்போது வாக்குறுதி இல்லை. {record}எழுத, '{first} 15 ஆம் தேதி தருவார்' போல சொல்லுங்க.",
        "mr": "{name} यांचे सध्या कोणतेही वचन नाही. {record}लिहिण्यासाठी सांगा, जसे '{first} 15 तारखेला देईल'.",
        "bn": "{name}-এর এখন কোনো কথা নেই। {record}লিখতে বলুন, যেমন '{first} 15 তারিখে দেবে'।",
    },
    "vaada_paid_part": {
        "hi": " ({paid} मिल चुके)", "en": " ({paid} received so far)", "ta": " ({paid} வந்துவிட்டது)",
        "mr": " ({paid} मिळाले)", "bn": " ({paid} পাওয়া গেছে)",
    },
    "vaada_today_list": {
        "hi": "आज के वादे: {list}। ", "en": "Due today: {list}. ", "ta": "இன்றைய வாக்குறுதிகள்: {list}. ",
        "mr": "आजची वचने: {list}. ", "bn": "আজকের কথা: {list}। ",
    },
    "vaada_missed_list": {
        "hi": "टूटे वादे: {list}। ", "en": "Missed promises: {list}. ", "ta": "தவறிய வாக்குறுதிகள்: {list}. ",
        "mr": "मोडलेली वचने: {list}. ", "bn": "ভাঙা কথা: {list}। ",
    },
    "vaada_board_none": {
        "hi": "आज किसी का वादा नहीं है, और कोई टूटा वादा भी नहीं।", "en": "No promises due today and none missed.",
        "ta": "இன்று வாக்குறுதி எதுவும் இல்லை, தவறியதும் இல்லை.", "mr": "आज कोणाचे वचन नाही, आणि मोडलेलेही नाही.",
        "bn": "আজ কারও কথা নেই, ভাঙা কথাও নেই।",
    },
    "vaada_cancel_confirm": {
        "hi": "{name} का वादा ({date}, {amount}) हटाऊँ? हिसाब में कुछ नहीं बदलेगा।",
        "en": "Remove {name}'s promise ({date}, {amount})? The account does not change.",
        "ta": "{name} வாக்குறுதியை ({date}, {amount}) நீக்கட்டுமா? கணக்கில் மாற்றம் இல்லை.",
        "mr": "{name} यांचे वचन ({date}, {amount}) काढू का? हिशोबात काही बदल नाही.",
        "bn": "{name}-এর কথা ({date}, {amount}) মুছে দেব? হিসাবে কিছু বদলাবে না।",
    },
    "vaada_cancelled": {
        "hi": "वादा हटा दिया।", "en": "Promise removed.", "ta": "வாக்குறுதி நீக்கப்பட்டது.", "mr": "वचन काढले.",
        "bn": "কথা মুছে দেওয়া হলো।",
    },
})

# Several entries in one sentence (app/multi.py). All five languages.
T.update({
    "multi_readback": {
        "hi": "{n} एंट्री: {lines}। {warn}सब सही? 'हाँ' बोलिए, या नाम लेकर बदलिए — जैसे '{ex} 150' या '{ex} हटाओ'।",
        "en": "{n} entries: {lines}. {warn}All correct? Say 'yes', or change one by name — like '{ex} 150' or 'remove {ex}'.",
        "ta": "{n} பதிவுகள்: {lines}. {warn}எல்லாம் சரியா? 'ஆமாம்' சொல்லுங்க, அல்லது பெயர் சொல்லி மாற்றுங்க — '{ex} 150' அல்லது '{ex} நீக்கு' போல.",
        "mr": "{n} नोंदी: {lines}. {warn}सगळे बरोबर? 'हो' म्हणा, किंवा नाव घेऊन बदला — जसे '{ex} 150' किंवा '{ex} काढा'.",
        "bn": "{n}টি এন্ট্রি: {lines}। {warn}সব ঠিক? 'হ্যাঁ' বলুন, বা নাম বলে বদলান — যেমন '{ex} 150' বা '{ex} বাদ দাও'।",
    },
    "multi_given": {"hi": "{name} — {amount} उधार", "en": "{name} — {amount} on credit", "ta": "{name} — {amount} கடன்",
                    "mr": "{name} — {amount} उधार", "bn": "{name} — {amount} ধার"},
    "multi_received": {"hi": "{name} से {amount} मिले", "en": "{amount} received from {name}",
                       "ta": "{name} இடமிருந்து {amount} வந்தது", "mr": "{name} यांच्याकडून {amount} मिळाले",
                       "bn": "{name}-এর থেকে {amount} পাওয়া গেল"},
    "multi_promise": {"hi": "{name} — {amount} {date} तक देंगे (वादा)", "en": "{name} will pay {amount} by {date} (promise)",
                      "ta": "{name} — {amount} {date}க்குள் தருவார் (வாக்கு)", "mr": "{name} — {amount} {date} पर्यंत देतील (वचन)",
                      "bn": "{name} — {amount} {date}-এর মধ্যে দেবেন (কথা)"},
    "multi_promise_saved": {"hi": " वादा भी लिखा: {amount}, {date} तक।", "en": " Promise noted too: {amount} by {date}.",
                            "ta": " வாக்கும் குறித்தது: {amount}, {date}க்குள்.", "mr": " वचनही लिहिले: {amount}, {date} पर्यंत.",
                            "bn": " কথাও লেখা হল: {amount}, {date}-এর মধ্যে।"},
    "multi_untyped": {"hi": "{name} — {amount}", "en": "{name} — {amount}", "ta": "{name} — {amount}",
                      "mr": "{name} — {amount}", "bn": "{name} — {amount}"},
    "multi_new_tag": {"hi": " (नया खाता)", "en": " (new)", "ta": " (புது கணக்கு)", "mr": " (नवीन खाते)", "bn": " (নতুন খাতা)"},
    "multi_guard_tag": {"hi": " ⚠ आम {lo}–{hi}", "en": " ⚠ usual {lo}–{hi}", "ta": " ⚠ வழக்கம் {lo}–{hi}",
                        "mr": " ⚠ नेहमी {lo}–{hi}", "bn": " ⚠ সাধারণত {lo}–{hi}"},
    "multi_guard_big": {"hi": " ⚠ बड़ी रकम", "en": " ⚠ large amount", "ta": " ⚠ பெரிய தொகை", "mr": " ⚠ मोठी रक्कम",
                        "bn": " ⚠ বড় অঙ্ক"},
    "multi_warn": {
        "hi": "ध्यान दें: ⚠ वाली रकम आम से बहुत अलग है। ", "en": "Check: the ⚠ amount is far from usual. ",
        "ta": "கவனிக்கவும்: ⚠ உள்ள தொகை வழக்கத்தை விட மிகவும் வேறு. ", "mr": "लक्ष द्या: ⚠ असलेली रक्कम नेहमीपेक्षा खूप वेगळी आहे. ",
        "bn": "খেয়াল করুন: ⚠ দেওয়া অঙ্কটা সাধারণের থেকে অনেক আলাদা। ",
    },
    "multi_ask_type": {
        "hi": "{names}: उधार दिया या पैसे मिले? 'उधार' या 'जमा' बोलिए।",
        "en": "{names}: given on credit, or money received? Say 'credit' or 'received'.",
        "ta": "{names}: கடன் கொடுத்ததா, பணம் வந்ததா? 'கடன்' அல்லது 'வந்தது' சொல்லுங்க.",
        "mr": "{names}: उधार दिले की पैसे मिळाले? 'उधार' किंवा 'जमा' म्हणा.",
        "bn": "{names}: ধার দিলেন, না টাকা পেলেন? 'ধার' বা 'জমা' বলুন।",
    },
    "multi_choose": {
        "hi": "{amount} वाली एंट्री किसकी है? {options}। नंबर बोलिए।", "en": "Whose is the {amount} entry? {options}. Say the number.",
        "ta": "{amount} பதிவு யாருடையது? {options}. எண் சொல்லுங்க.", "mr": "{amount} ची नोंद कोणाची? {options}. क्रमांक सांगा.",
        "bn": "{amount}-এর এন্ট্রি কার? {options}। নম্বর বলুন।",
    },
    "multi_same_or_new": {
        "hi": "{amount} वाली एंट्री — {new}: इनमें से कोई है, {options}, या नया खाता? नंबर बोलिए या 'नया'।",
        "en": "The {amount} entry — {new}: is it one of these, {options}, or a new account? Say the number or 'new'.",
        "ta": "{amount} பதிவு — {new}: இவர்களில் ஒருவரா, {options}, அல்லது புது கணக்கா? எண் அல்லது 'புது' சொல்லுங்க.",
        "mr": "{amount} ची नोंद — {new}: यांपैकी कोणी आहे, {options}, की नवीन खाते? क्रमांक किंवा 'नवीन' सांगा.",
        "bn": "{amount}-এর এন্ট্রি — {new}: এঁদের কেউ, {options}, না নতুন খাতা? নম্বর বা 'নতুন' বলুন।",
    },
    "multi_saved": {"hi": "{n} एंट्री सेव हुईं। {bals}।", "en": "{n} entries saved. {bals}.", "ta": "{n} பதிவுகள் சேமிக்கப்பட்டன. {bals}.",
                    "mr": "{n} नोंदी जतन झाल्या. {bals}.", "bn": "{n}টি এন্ট্রি সেভ হয়েছে। {bals}।"},
    "multi_bal": {"hi": "{name} का अब {bal} बाकी", "en": "{name} now owes {bal}", "ta": "{name} மீதி இப்போது {bal}",
                  "mr": "{name} यांचे आता {bal} बाकी", "bn": "{name}-এর এখন {bal} বাকি"},
    "multi_what_change": {
        "hi": "किस एंट्री को बदलना है? नाम और नई रकम बोलिए, जैसे '{ex} 150', या '{ex} हटाओ'।",
        "en": "Which entry should change? Say the name and the new amount, like '{ex} 150', or 'remove {ex}'.",
        "ta": "எந்த பதிவை மாற்றணும்? பெயரும் புது தொகையும் சொல்லுங்க, '{ex} 150' அல்லது '{ex} நீக்கு' போல.",
        "mr": "कोणती नोंद बदलायची? नाव आणि नवी रक्कम सांगा, जसे '{ex} 150', किंवा '{ex} काढा'.",
        "bn": "কোন এন্ট্রি বদলাবেন? নাম আর নতুন টাকা বলুন, যেমন '{ex} 150', বা '{ex} বাদ দাও'।",
    },
    "multi_removed": {"hi": "{name} वाली एंट्री हटा दी। ", "en": "Removed {name}'s entry. ", "ta": "{name} பதிவு நீக்கப்பட்டது. ",
                      "mr": "{name} यांची नोंद काढली. ", "bn": "{name}-এর এন্ট্রি বাদ দিলাম। "},
})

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
    "wa_self": {
        "hi": "मैं WhatsApp खुद नहीं भेज सकता — बिल के नीचे 'WhatsApp पर बिल भेजें' दबाइए, PDF के साथ आप भेजिए।",
        "en": "I can't send WhatsApp messages myself — tap 'Send bill on WhatsApp' under the bill and send it from there, PDF included.",
        "mr": "मी WhatsApp स्वतः पाठवू शकत नाही — बिलाखाली 'WhatsApp वर बिल पाठवा' दाबा आणि तुम्ही पाठवा.",
        "ta": "நான் WhatsApp தானாக அனுப்ப முடியாது — பில்லின் கீழே உள்ள WhatsApp பட்டனை அழுத்தி நீங்கள் அனுப்புங்க.",
        "bn": "আমি নিজে WhatsApp পাঠাতে পারি না — বিলের নিচে 'WhatsApp-এ বিল পাঠান' টিপে আপনি পাঠান।",
    },
    "bill_not_stocked": {
        "hi": " '{seg}' आपके स्टॉक में नहीं है — दाम के साथ बोलिए तो बिल में जोड़ दूँ, जैसे '{seg} 25'।",
        "en": " '{seg}' is not in your stock — say it with a price to add it, like '{seg} 25'.",
        "mr": " '{seg}' तुमच्या स्टॉकमध्ये नाही — किंमत सांगितली तर बिलात टाकतो, जसे '{seg} 25'.",
        "ta": " '{seg}' உங்க ஸ்டாக்கில் இல்லை — விலையோடு சொன்னால் பில்லில் சேர்க்கிறேன், '{seg} 25' போல.",
        "bn": " '{seg}' আপনার স্টকে নেই — দাম সহ বললে বিলে যোগ করব, যেমন '{seg} 25'।",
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
    "bill_start": {
        "hi": "नया बिल शुरू। सामान बोलिए, जैसे 'टाटा नमक 2 पैकेट'।",
        "en": "New bill started. Say the items, like 'Tata salt 2 packets'.",
        "mr": "नवीन बिल सुरू. सामान सांगा, जसे 'टाटा मीठ 2 पाकीट'.",
        "bn": "নতুন বিল শুরু। জিনিস বলুন, যেমন 'টাটা নুন 2 প্যাকেট'।",
        "ta": "புது பில் தொடங்கியது. பொருள் சொல்லுங்க, 'டாடா உப்பு 2 பாக்கெட்' போல.",
    },
    "bill_start_cust": {
        "hi": "{name} का बिल शुरू। सामान बोलिए, जैसे 'टाटा नमक 2 पैकेट'।",
        "en": "Bill for {name} started. Say the items, like 'Tata salt 2 packets'.",
        "mr": "{name} यांचे बिल सुरू. सामान सांगा, जसे 'टाटा मीठ 2 पाकीट'.",
        "bn": "{name}-এর বিল শুরু। জিনিস বলুন, যেমন 'টাটা নুন 2 প্যাকেট'।",
        "ta": "{name} பில் தொடங்கியது. பொருள் சொல்லுங்க, 'டாடா உப்பு 2 பாக்கெட்' போல.",
    },
    "bill_help": {
        "hi": "बिल चालू है (कुल {total})। और सामान बोलिए, 'बस' बोलिए, या 'बिल रद्द'।",
        "en": "A bill is open (total {total}). Say more items, 'done', or 'cancel bill'.",
    },
    "bill_ask_pay": {
        "hi": "कुल {total}, {n} सामान। पैसे कैसे — नकद, UPI, या उधार (किसके खाते में)?",
        "en": "Total {total} for {n} items. How is it paid — cash, UPI, or on credit (whose account)?",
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
        "hi": "उधार किसके खाते में लिखूँ? नाम बोलिए।", "en": "Whose account should the credit go to? Say the name.",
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
    "guard_price": {
        "hi": " ध्यान दें: {name} आम तौर पर {usual} प्रति {unit} बिकता है — {each} प्रति {unit} सही है?",
        "en": " Check: {name} usually sells at {usual} per {unit} — is {each} per {unit} right?",
    },
    "guard_bill": {
        "hi": "ध्यान दें: {lines} — दाम आम से बहुत अलग है। ",
        "en": "Check: {lines} — price is far from usual. ",
    },
}
T.update(B)

# Shop-counter replies in Tamil, Marathi and Bengali (so every reply is in the shop's language)
for _lang, _d in (("ta", {
 "bill_added": "சேர்த்தேன்: {lines}. இதுவரை மொத்தம் {total}. வேறு ஏதாவது? முடிந்தால் 'போதும்' சொல்லுங்க.",
 "bill_added_short": "சேர்த்தேன்: {lines}.",
 "bill_ask_price": "{item} — எவ்வளவு ரூபாய்?",
 "bill_ask_qty": "{item} — எத்தனை {unit}?",
 "bill_total_now": "சரி. இதுவரை மொத்தம் {total}. வேறு ஏதாவது? முடிந்தால் 'போதும்' சொல்லுங்க.",
 "bill_updated": "மாற்றினேன்: {lines}. இதுவரை மொத்தம் {total}.",
 "bill_short_warn": " ஸ்டாக்கில் {name} {left} மட்டுமே இருந்தது — ஸ்டாக்கை புதுப்பியுங்க.",
 "bill_unknown": " '{seg}' புரியவில்லை — விலையுடன் சொல்லுங்க, 'கொத்தமல்லி 20' போல.",
 "bill_choose": "எந்த {cat}? {options}. எண் அல்லது பிராண்ட் சொல்லுங்க.",
 "bill_removed": "{name} நீக்கினேன். இப்போது மொத்தம் {total}.",
 "bill_empty": "பில் இன்னும் காலி. பொருள் சொல்லுங்க, 'டாடா உப்பு 2 பாக்கெட்' போல.",
 "bill_help": "பில் திறந்துள்ளது (மொத்தம் {total}). மேலும் பொருள் சொல்லுங்க, 'போதும்', அல்லது 'பில் ரத்து'.",
 "bill_ask_pay": "மொத்தம் {total}, {n} பொருட்கள். பணம் எப்படி — ரொக்கம், UPI, அல்லது கடன் (யார் கணக்கில்)?",
 "bill_ask_pay_cust": "மொத்தம் {total}, {n} பொருட்கள். {name} கணக்கில் கடனாக எழுதட்டுமா? அல்லது ரொக்கம் / UPI சொல்லுங்க.",
 "bill_ask_due_customer": "{paid} வந்தது. மீதி {due} யார் கணக்கில் எழுதணும்? பெயர் சொல்லுங்க.",
 "bill_ask_customer": "கடன் யார் கணக்கில் எழுதணும்? பெயர் சொல்லுங்க.",
 "pay_cash": "முழுவதும் ரொக்கம்",
 "pay_upi": "முழுவதும் UPI",
 "pay_udhaar": "முழுவதும் {name} கணக்கில் கடன் (மீதி {old} இலிருந்து {new})",
 "pay_part": "{paid} {method}, மீதி {due} {name} கணக்கில் (மீதி {old} இலிருந்து {new})",
 "method_cash": "ரொக்கம்",
 "method_upi": "UPI",
 "bill_confirm": "பில் {total}: {pay}. சேமிக்கட்டுமா? 'ஆமாம்' சொல்லுங்க.",
 "bill_saved": "பில் #{id} சேமித்தேன், {total}. ஸ்டாக் குறைத்தேன்.",
 "bill_saved_due": " {name} மீதி இப்போது {bal}.",
 "low_after": " குறைவாக உள்ளது: {names}.",
 "bill_cancelled": "பில் ரத்து. எதுவும் சேமிக்கவில்லை.",
 "bill_change": "என்ன மாற்றணும்? பொருள், விலை அல்லது பணம் சொல்லுங்க.",
 "void_confirm": "கடைசி பில் #{id}: {total}, {n} பொருட்கள். முழு பில்லையும் ரத்து செய்யட்டுமா? பொருட்கள் ஸ்டாக்கிற்கு திரும்பும், பதிவு அழியாது.",
 "bill_voided": "பில் #{id} ரத்து, பொருட்கள் ஸ்டாக்கிற்கு திரும்பின.",
 "stock_confirm": "ஸ்டாக் வந்தது: {lines}. சரியா?",
 "stock_saved": "ஸ்டாக் சேர்த்தேன். {lines}.",
 "stock_need_qty": "{name} எவ்வளவு வந்தது? '{name} 20 பாக்கெட் வந்தது' போல.",
 "stock_unknown": "'{seg}' உங்கள் பொருள் பட்டியலில் இல்லை. 📦 ஸ்டாக் டேபில் 'புது பொருள்' மூலம் சேருங்க.",
 "stock_left": "{name}: {qty} மீதி உள்ளது{low}.",
 "low_tag": " (குறைவு, வாங்குங்க)",
 "low_stock": "குறைவான ஸ்டாக்: {lines}.",
 "low_stock_none": "எல்லா பொருட்களும் போதுமான அளவில் உள்ளன.",
 "sales_today": "இன்று {n} பில்கள், மொத்த விற்பனை {total} — ரொக்கம் {cash}, UPI {upi}, கடன் {udhaar}.",
 "stock_note": " ஸ்டாக்: {name} {qty} மீதி.",
 "guard_price": " கவனிக்கவும்: {name} வழக்கமாக ஒரு {unit} {usual} — ஒரு {unit} {each} சரியா?",
 "guard_bill": "கவனிக்கவும்: {lines} — விலை வழக்கத்தை விட மிகவும் வேறுபடுகிறது. "
}), ("mr", {
 "bill_added": "जोडले: {lines}. आतापर्यंत एकूण {total}. आणखी काही? झाले तर 'बस' म्हणा.",
 "bill_added_short": "जोडले: {lines}.",
 "bill_ask_price": "{item} — किती रुपये?",
 "bill_ask_qty": "{item} — किती {unit}?",
 "bill_total_now": "ठीक. आतापर्यंत एकूण {total}. आणखी काही? झाले तर 'बस' म्हणा.",
 "bill_updated": "बदलले: {lines}. आतापर्यंत एकूण {total}.",
 "bill_short_warn": " स्टॉकमध्ये {name} फक्त {left} होते — स्टॉक अपडेट करा.",
 "bill_unknown": " '{seg}' समजले नाही — किमतीसह सांगा, जसे 'कोथिंबीर 20'.",
 "bill_choose": "कोणते {cat}? {options}. क्रमांक किंवा ब्रँड सांगा.",
 "bill_removed": "{name} काढले. आता एकूण {total}.",
 "bill_empty": "बिल अजून रिकामे आहे. सामान सांगा, जसे 'टाटा मीठ 2 पाकीट'.",
 "bill_help": "बिल चालू आहे (एकूण {total}). आणखी सामान सांगा, 'बस' म्हणा, किंवा 'बिल रद्द'.",
 "bill_ask_pay": "एकूण {total}, {n} वस्तू. पैसे कसे — रोख, UPI, की उधार (कोणाच्या खात्यात)?",
 "bill_ask_pay_cust": "एकूण {total}, {n} वस्तू. {name} यांच्या खात्यात उधार लिहू? किंवा रोख / UPI सांगा.",
 "bill_ask_due_customer": "{paid} मिळाले. बाकी {due} कोणाच्या खात्यात लिहू? नाव सांगा.",
 "bill_ask_customer": "उधार कोणाच्या खात्यात लिहू? नाव सांगा.",
 "pay_cash": "पूर्ण रोख",
 "pay_upi": "पूर्ण UPI ने",
 "pay_udhaar": "पूर्ण {name} यांच्या खात्यात उधार (बाकी {old} वरून {new})",
 "pay_part": "{paid} {method}, बाकी {due} {name} यांच्या खात्यात (बाकी {old} वरून {new})",
 "method_cash": "रोख",
 "method_upi": "UPI",
 "bill_confirm": "बिल {total}: {pay}. जतन करू? 'हो' म्हणा.",
 "bill_saved": "बिल #{id} जतन झाले, {total}. स्टॉक कमी केला.",
 "bill_saved_due": " {name} यांचे आता {bal} बाकी.",
 "low_after": " कमी उरले: {names}.",
 "bill_cancelled": "बिल रद्द. काहीही जतन झाले नाही.",
 "bill_change": "काय बदलायचे? सामान, किंमत किंवा पेमेंट सांगा.",
 "void_confirm": "मागचे बिल #{id}: {total}, {n} वस्तू. पूर्ण बिल रद्द करू? सामान स्टॉकमध्ये परत जाईल, नोंद पुसली जाणार नाही.",
 "bill_voided": "बिल #{id} रद्द झाले, सामान स्टॉकमध्ये परत.",
 "stock_confirm": "स्टॉक आला: {lines}. बरोबर आहे का?",
 "stock_saved": "स्टॉक जोडला. {lines}.",
 "stock_need_qty": "{name} किती आले? जसे '{name} 20 पाकीट आले'.",
 "stock_unknown": "'{seg}' सामानाच्या यादीत नाही. 📦 स्टॉक टॅबमध्ये 'नवीन सामान' मधून जोडा.",
 "stock_left": "{name}: {qty} उरले आहे{low}.",
 "low_tag": " (कमी आहे, मागवा)",
 "low_stock": "कमी स्टॉक: {lines}.",
 "low_stock_none": "सर्व सामान पुरेसे आहे, काहीही कमी नाही.",
 "sales_today": "आज {n} बिले, एकूण विक्री {total} — रोख {cash}, UPI {upi}, उधार {udhaar}.",
 "stock_note": " स्टॉक: {name} {qty} उरले.",
 "guard_price": " लक्ष द्या: {name} नेहमी {usual} प्रति {unit} विकले जाते — {each} प्रति {unit} बरोबर आहे का?",
 "guard_bill": "लक्ष द्या: {lines} — किंमत नेहमीपेक्षा खूप वेगळी आहे. "
}), ("bn", {
 "bill_added": "যোগ করলাম: {lines}। এ পর্যন্ত মোট {total}। আর কিছু? হয়ে গেলে 'ব্যস' বলুন।",
 "bill_added_short": "যোগ করলাম: {lines}।",
 "bill_ask_price": "{item} — কত টাকা?",
 "bill_ask_qty": "{item} — কত {unit}?",
 "bill_total_now": "ঠিক আছে। এ পর্যন্ত মোট {total}। আর কিছু? হয়ে গেলে 'ব্যস' বলুন।",
 "bill_updated": "বদলালাম: {lines}। এ পর্যন্ত মোট {total}।",
 "bill_short_warn": " স্টকে {name} মাত্র {left} ছিল — স্টক আপডেট করে নিন।",
 "bill_unknown": " '{seg}' বোঝা গেল না — দাম সহ বলুন, যেমন 'ধনেপাতা 20'।",
 "bill_choose": "কোন {cat}? {options}। নম্বর বা ব্র্যান্ড বলুন।",
 "bill_removed": "{name} বাদ দিলাম। এখন মোট {total}।",
 "bill_empty": "বিল এখনও খালি। জিনিস বলুন, যেমন 'টাটা নুন 2 প্যাকেট'।",
 "bill_help": "বিল চলছে (মোট {total})। আরও জিনিস বলুন, 'ব্যস' বলুন, বা 'বিল বাতিল'।",
 "bill_ask_pay": "মোট {total}, {n}টি জিনিস। টাকা কীভাবে — নগদ, UPI, না ধার (কার খাতায়)?",
 "bill_ask_pay_cust": "মোট {total}, {n}টি জিনিস। {name}-এর খাতায় ধার লিখব? নাকি নগদ / UPI বলুন।",
 "bill_ask_due_customer": "{paid} পাওয়া গেল। বাকি {due} কার খাতায় লিখব? নাম বলুন।",
 "bill_ask_customer": "ধার কার খাতায় লিখব? নাম বলুন।",
 "pay_cash": "পুরো নগদ",
 "pay_upi": "পুরো UPI-তে",
 "pay_udhaar": "পুরোটা {name}-এর খাতায় ধার (বাকি {old} থেকে {new})",
 "pay_part": "{paid} {method}, বাকি {due} {name}-এর খাতায় (বাকি {old} থেকে {new})",
 "method_cash": "নগদ",
 "method_upi": "UPI",
 "bill_confirm": "বিল {total}: {pay}। সেভ করব? 'হ্যাঁ' বলুন।",
 "bill_saved": "বিল #{id} সেভ হয়েছে, {total}। স্টক কমিয়ে দিলাম।",
 "bill_saved_due": " {name}-এর এখন {bal} বাকি।",
 "low_after": " কম আছে: {names}।",
 "bill_cancelled": "বিল বাতিল। কিছু সেভ হয়নি।",
 "bill_change": "কী বদলাতে হবে? জিনিস, দাম বা পেমেন্ট বলুন।",
 "void_confirm": "আগের বিল #{id}: {total}, {n}টি জিনিস। পুরো বিল বাতিল করব? জিনিস স্টকে ফিরবে, রেকর্ড মুছবে না।",
 "bill_voided": "বিল #{id} বাতিল হয়েছে, জিনিস স্টকে ফিরেছে।",
 "stock_confirm": "স্টক এসেছে: {lines}। ঠিক আছে?",
 "stock_saved": "স্টক যোগ হয়েছে। {lines}।",
 "stock_need_qty": "{name} কত এসেছে? যেমন '{name} 20 প্যাকেট এসেছে'।",
 "stock_unknown": "'{seg}' আপনার জিনিসের তালিকায় নেই। 📦 স্টক ট্যাবে 'নতুন জিনিস' দিয়ে যোগ করুন।",
 "stock_left": "{name}: {qty} বাকি আছে{low}।",
 "low_tag": " (কম আছে, আনিয়ে নিন)",
 "low_stock": "কম স্টক: {lines}।",
 "low_stock_none": "সব জিনিস যথেষ্ট আছে, কিছু কম নেই।",
 "sales_today": "আজ {n}টি বিল, মোট বিক্রি {total} — নগদ {cash}, UPI {upi}, ধার {udhaar}।",
 "stock_note": " স্টক: {name} {qty} বাকি।",
 "guard_price": " খেয়াল করুন: {name} সাধারণত প্রতি {unit} {usual} — প্রতি {unit} {each} ঠিক?",
 "guard_bill": "খেয়াল করুন: {lines} — দাম সাধারণের থেকে অনেক আলাদা। "
})):
    for _k, _v in _d.items():
        T[_k][_lang] = _v

T.update({
    # "two packet got damaged": which goods?
    "damage_which": {
        "hi": "कौन सा सामान खराब हुआ? जैसे बोलिए: '2 पैकेट मैगी खराब हो गई'।",
        "en": "Which item got damaged? Say it like: '2 packets of Maggi got damaged'.",
        "ta": "எந்த பொருள் கெட்டுப்போனது? இப்படி சொல்லுங்க: '2 பாக்கெட் மேகி கெட்டுப்போச்சு'.",
        "mr": "कोणते सामान खराब झाले? असे सांगा: '2 पाकीट मॅगी खराब झाली'.",
        "bn": "কোন জিনিস নষ্ট হয়েছে? এভাবে বলুন: '2 প্যাকেট ম্যাগি নষ্ট হয়েছে'।",
    },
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
    "shop_closed": {
        "hi": "दुकान बंद। आज का हिसाब सेव है। कल मिलते हैं 🙏", "en": "Shop closed. Today's accounts are saved. See you tomorrow 🙏",
        "ta": "கடை மூடப்பட்டது. இன்றைய கணக்கு சேமிக்கப்பட்டது. நாளை சந்திப்போம் 🙏",
        "mr": "दुकान बंद. आजचा हिशोब जतन झाला. उद्या भेटू 🙏", "bn": "দোকান বন্ধ। আজকের হিসাব সেভ হয়েছে। কাল দেখা হবে 🙏",
    },
    "shop_open": {
        "hi": "ठीक है, दुकान खुली है।", "en": "OK, the shop stays open.", "ta": "சரி, கடை திறந்தே உள்ளது.",
        "mr": "ठीक आहे, दुकान उघडे आहे.", "bn": "ঠিক আছে, দোকান খোলা আছে।",
    },
    "remind_then_close": {
        "hi": " भेजने के बाद 'दुकान बंद' बोलिए।", "en": " After sending them, say 'close the shop'.",
        "ta": " அனுப்பிய பிறகு 'கடை மூடு' சொல்லுங்கள்.", "mr": " पाठवल्यानंतर 'दुकान बंद' म्हणा.",
        "bn": " পাঠানোর পর 'দোকান বন্ধ' বলুন।",
    },
    "remind_prepared": {
        "hi": "{n} रिमाइंडर तैयार हैं, 'याद दिलाओ' टैब में। हर एक पर WhatsApp दबाकर भेजिए।",
        "en": "{n} reminders are ready in the Reminders tab. Tap WhatsApp on each to send.",
        "ta": "{n} நினைவூட்டல்கள் தயார், நினைவூட்டல் பகுதியில். ஒவ்வொன்றிலும் WhatsApp அழுத்தி அனுப்புங்கள்.",
        "mr": "{n} आठवणी तयार आहेत, 'आठवण' टॅबमध्ये. प्रत्येकावर WhatsApp दाबून पाठवा.",
        "bn": "{n}টি রিমাইন্ডার তৈরি, রিমাইন্ডার ট্যাবে। প্রতিটায় WhatsApp টিপে পাঠান।",
    },
    "self_ready": {
        "hi": "आज का हिसाब आपके WhatsApp के लिए तैयार है। बटन दबाकर भेजिए।",
        "en": "Today's accounts are ready for your own WhatsApp. Tap the button to send.",
        "ta": "இன்றைய கணக்கு உங்கள் WhatsApp-க்கு தயார். பொத்தானை அழுத்தி அனுப்புங்கள்.",
        "mr": "आजचा हिशोब तुमच्या WhatsApp साठी तयार आहे. बटण दाबून पाठवा.",
        "bn": "আজকের হিসাব আপনার WhatsApp-এর জন্য তৈরি। বোতাম টিপে পাঠান।",
    },
    "answer_first": {
        "hi": "दुकान बंद से पहले यह एंट्री पूरी कीजिए — ", "en": "Before closing, finish this entry — ",
        "ta": "கடை மூடுவதற்கு முன் இந்தப் பதிவை முடியுங்கள் — ", "mr": "दुकान बंद करण्याआधी ही नोंद पूर्ण करा — ",
        "bn": "দোকান বন্ধের আগে এই এন্ট্রিটা শেষ করুন — ",
    },
    "entry_first": {
        "hi": "पहले यह एंट्री पूरी कीजिए, फिर लिमिट बोलिए — ", "en": "First finish this entry, then say the limit — ",
        "ta": "முதலில் இந்தப் பதிவை முடியுங்கள், பிறகு வரம்பு சொல்லுங்கள் — ",
        "mr": "आधी ही नोंद पूर्ण करा, मग लिमिट सांगा — ",
        "bn": "আগে এই এন্ট্রিটা শেষ করুন, তারপর লিমিট বলুন — ",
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
        "en": "There are {n} accounts with this name. Say it with the landmark, like '{example}'s number…'.",
        "ta": "இந்தப் பெயரில் {n} கணக்குகள் உள்ளன. அடையாளத்துடன் சொல்லுங்கள், உதா: '{example} எண்…'.",
        "mr": "या नावाची {n} खाती आहेत. ओळखीसह सांगा, जसे '{example} चा नंबर…'.",
        "bn": "এই নামে {n}টি খাতা আছে। পরিচয় সহ বলুন, যেমন '{example}-এর নম্বর…'।",
    },
})
# Damaged / expired goods taken out of stock ("2 doodh kharab ho gaye")
T.update({
    "damage_confirm": {
        "hi": "खराब माल: {lines}। स्टॉक से हटा दूँ? 'हाँ' बोलिए।", "en": "Damaged goods: {lines}. Take them out of stock? Say 'yes'.",
        "ta": "சேதமான பொருள்: {lines}. ஸ்டாக்கிலிருந்து நீக்கட்டுமா? 'ஆமாம்' சொல்லுங்க.",
        "mr": "खराब माल: {lines}. स्टॉकमधून काढू? 'हो' म्हणा.", "bn": "নষ্ট মাল: {lines}। স্টক থেকে বাদ দেব? 'হ্যাঁ' বলুন।",
    },
    "damage_saved": {
        "hi": "स्टॉक से हटा दिया। {lines}।", "en": "Taken out of stock. {lines}.", "ta": "ஸ்டாக்கிலிருந்து நீக்கினேன். {lines}.",
        "mr": "स्टॉकमधून काढले. {lines}.", "bn": "স্টক থেকে বাদ দিলাম। {lines}।",
    },
    "damage_need_qty": {
        "hi": "{name} कितने खराब हुए? जैसे '{name} 2 पैकेट खराब'।", "en": "How many {name} were damaged? Like '{name} 2 packets damaged'.",
        "ta": "{name} எத்தனை சேதம்? '{name} 2 பாக்கெட் கெட்டுப்போச்சு' போல.", "mr": "{name} किती खराब झाले? जसे '{name} 2 पाकीट खराब'.",
        "bn": "{name} কতগুলো নষ্ট হল? যেমন '{name} 2 প্যাকেট নষ্ট'।",
    },
    "damage_none": {
        "hi": "{names} का स्टॉक पहले से 0 है, हटाने को कुछ नहीं। माल आए तो बोलिए, जैसे '{first} 12 आए'।",
        "en": "{names} is already at 0 in stock, nothing to take out. When goods arrive, say '{first} 12 arrived'.",
        "ta": "{names} ஸ்டாக் ஏற்கனவே 0, நீக்க எதுவும் இல்லை. சரக்கு வந்தால் '{first} 12 வந்தது' என்று சொல்லுங்கள்.",
        "mr": "{names} चा स्टॉक आधीच 0 आहे, काढायला काही नाही. माल आला की सांगा, जसे '{first} 12 आले'.",
        "bn": "{names}-এর স্টক আগেই 0, বাদ দেওয়ার কিছু নেই। মাল এলে বলুন, যেমন '{first} 12 এল'।",
    },
    "damage_only": {
        "hi": " (स्टॉक में सिर्फ़ {left} था, उतना ही हटेगा)", "en": " (only {left} was in stock, so only that is removed)",
        "ta": " (ஸ்டாக்கில் {left} மட்டுமே இருந்தது)", "mr": " (स्टॉकमध्ये फक्त {left} होते)", "bn": " (স্টকে মাত্র {left} ছিল)",
    },
    "dmg_spoiled": {"hi": "खराब", "en": "spoiled", "ta": "கெட்டுப்போனது", "mr": "खराब", "bn": "নষ্ট"},
    "dmg_expired": {"hi": "एक्सपायर", "en": "expired", "ta": "காலாவதி", "mr": "एक्सपायर", "bn": "মেয়াদ শেষ"},
    "dmg_broken": {"hi": "टूटा/फूटा", "en": "broken", "ta": "உடைந்தது", "mr": "फुटले", "bn": "ভাঙা"},
    "dmg_rats": {"hi": "चूहों ने काटा", "en": "eaten by rats", "ta": "எலி கடித்தது", "mr": "उंदराने कुरतडले", "bn": "ইঁদুরে কেটেছে"},
})
# "kal kya lana hai?": the shopping list from the last 7 days of sales (kharid.py)
T.update({
    "buy_title": {"hi": "कल लाना है", "en": "To buy", "mr": "उद्या आणायचं", "ta": "வாங்க வேண்டியது", "bn": "আনতে হবে"},
    "buy_list": {
        "hi": "कल लाना है: {lines}। लिस्ट स्टॉक टैब में है, वहाँ बदल सकते हैं।",
        "en": "To buy: {lines}. The list is in the Stock tab, you can change it there.",
        "mr": "उद्या आणायचं: {lines}. यादी स्टॉक टॅबमध्ये आहे, तिथे बदलू शकता.",
        "ta": "வாங்க வேண்டியது: {lines}. பட்டியல் ஸ்டாக் பகுதியில் உள்ளது, அங்கே மாற்றலாம்.",
        "bn": "আনতে হবে: {lines}। তালিকা স্টক ট্যাবে আছে, সেখানে বদলাতে পারেন।",
    },
    "buy_none": {
        "hi": "अभी कुछ लाने की ज़रूरत नहीं, स्टॉक पूरा है।", "en": "Nothing to buy right now, stock is enough.",
        "mr": "आत्ता काही आणायची गरज नाही, स्टॉक पुरेसा आहे.", "ta": "இப்போது எதுவும் வாங்க வேண்டாம், ஸ்டாக் போதும்.",
        "bn": "এখন কিছু আনার দরকার নেই, স্টক যথেষ্ট।",
    },
    "buy_item": {
        "hi": "{name}: {qty} लाना है। पिछले {days} दिन में {sold} बिका, अभी {left} बचा है।",
        "en": "{name}: buy {qty}. {sold} sold in the last {days} days, {left} left now.",
        "mr": "{name}: {qty} आणायचं. मागच्या {days} दिवसांत {sold} विकलं, आत्ता {left} उरलं आहे.",
        "ta": "{name}: {qty} வாங்க வேண்டும். கடந்த {days} நாளில் {sold} விற்றது, இப்போது {left} உள்ளது.",
        "bn": "{name}: {qty} আনতে হবে। গত {days} দিনে {sold} বিক্রি হয়েছে, এখন {left} আছে।",
    },
    "buy_item_none": {
        "hi": "{name} अभी लाने की ज़रूरत नहीं, {left} बचा है।", "en": "No need to buy {name} now, {left} left.",
        "mr": "{name} आत्ता आणायची गरज नाही, {left} उरलं आहे.", "ta": "{name} இப்போது வாங்க வேண்டாம், {left} உள்ளது.",
        "bn": "{name} এখন আনার দরকার নেই, {left} আছে।",
    },
})
T.update({
    "wake_yes": {"hi": "जी, बोलिए।", "en": "Yes, go ahead.", "mr": "हो, बोला.", "ta": "சொல்லுங்கள்.", "bn": "হ্যাঁ, বলুন।"},
})
FALLBACK = {"mr": "hi", "ta": "en", "bn": "en", "hi": "en", "en": "hi", "te": "en", "kn": "en"}
# shop languages with a translated screen but no voice replies yet (beta): replies follow what is spoken
SCREEN_ONLY = ("te", "kn")

# Credit limits (app/limits.py)
T.update({
    "limit_warn": {
        "hi": "ध्यान दें: {name} की उधार लिमिट {limit} है, इससे {new} हो जाएगा। फिर भी लिखना है तो 'हाँ', नहीं तो 'नहीं'।",
        "en": "Note: {name}'s credit limit is {limit}; this takes it to {new}. Say 'yes' to write it anyway, or 'no'.",
        "mr": "लक्ष द्या: {name} यांची उधार मर्यादा {limit} आहे, यामुळे {new} होईल. तरीही लिहायचे तर 'हो', नाहीतर 'नाही'.",
        "bn": "খেয়াল করুন: {name}-এর ধারের সীমা {limit}, এতে {new} হয়ে যাবে। তবুও লিখতে 'হ্যাঁ', না হলে 'না' বলুন।",
        "ta": "கவனிக்கவும்: {name} கடன் வரம்பு {limit}, இதனால் {new} ஆகும். இருந்தாலும் எழுத 'ஆமாம்', வேண்டாமென்றால் 'இல்லை'."},
    "limit_ask_set": {
        "hi": "{name} की उधार लिमिट {limit} रख दूँ?", "en": "Set {name}'s credit limit to {limit}?",
        "mr": "{name} यांची उधार मर्यादा {limit} ठेवू?", "bn": "{name}-এর ধারের সীমা {limit} রাখব?",
        "ta": "{name} கடன் வரம்பை {limit} ஆக வைக்கவா?"},
    "limit_ask_remove": {
        "hi": "{name} की उधार लिमिट ({limit}) हटा दूँ?", "en": "Remove {name}'s credit limit ({limit})?",
        "mr": "{name} यांची उधार मर्यादा ({limit}) काढू?", "bn": "{name}-এর ধারের সীমা ({limit}) তুলে দেব?",
        "ta": "{name} கடன் வரம்பை ({limit}) நீக்கவா?"},
    "limit_saved": {
        "hi": "ठीक है। {name} की उधार लिमिट अब {limit} है।", "en": "Done. {name}'s credit limit is now {limit}.",
        "mr": "ठीक आहे. {name} यांची उधार मर्यादा आता {limit} आहे.", "bn": "ঠিক আছে। {name}-এর ধারের সীমা এখন {limit}।",
        "ta": "சரி. {name} கடன் வரம்பு இப்போது {limit}."},
    "limit_over_now": {
        "hi": " अभी {bal} बाकी है, जो लिमिट से ज़्यादा है।", "en": " They owe {bal} now, which is over the limit.",
        "mr": " आत्ता {bal} बाकी आहे, जे मर्यादेपेक्षा जास्त आहे.", "bn": " এখন {bal} বাকি, যা সীমার বেশি।",
        "ta": " இப்போது {bal} மீதி, இது வரம்பை விட அதிகம்."},
    "limit_removed": {
        "hi": "{name} की उधार लिमिट हटा दी।", "en": "{name}'s credit limit is removed.",
        "mr": "{name} यांची उधार मर्यादा काढली.", "bn": "{name}-এর ধারের সীমা তুলে দেওয়া হল।",
        "ta": "{name} கடன் வரம்பு நீக்கப்பட்டது."},
    "limit_is": {
        "hi": "{name} की उधार लिमिट {limit} है, अभी {bal} बाकी है।", "en": "{name}'s credit limit is {limit}; they owe {bal}.",
        "mr": "{name} यांची उधार मर्यादा {limit} आहे, आत्ता {bal} बाकी आहे.", "bn": "{name}-এর ধারের সীমা {limit}, এখন {bal} বাকি।",
        "ta": "{name} கடன் வரம்பு {limit}, இப்போது {bal} மீதி."},
    "limit_none": {
        "hi": "{name} की कोई उधार लिमिट नहीं है।", "en": "{name} has no credit limit.",
        "mr": "{name} यांची कोणतीही उधार मर्यादा नाही.", "bn": "{name}-এর কোনো ধারের সীমা নেই।",
        "ta": "{name} க்கு கடன் வரம்பு இல்லை."},
    "limit_no_such": {
        "hi": "{name} नाम का कोई खाता नहीं मिला। पहले उनका उधार लिखिए, फिर लिमिट बोलिए।",
        "en": "No account found for {name}. Write their first credit entry, then set the limit.",
        "mr": "{name} नावाचे खाते सापडले नाही. आधी त्यांची उधारी लिहा, मग लिमिट सांगा.",
        "bn": "{name} নামে কোনো খাতা পাওয়া যায়নি। আগে ওনার বাকি লিখুন, তারপর লিমিট বলুন।",
        "ta": "{name} பெயரில் கணக்கு இல்லை. முதலில் அவர்களின் கடனை எழுதுங்கள், பிறகு வரம்பு சொல்லுங்கள்."},
    "limit_which": {
        "hi": "किसकी लिमिट? नाम के साथ बोलिए, जैसे 'रमेश की लिमिट 1000'।",
        "en": "Whose limit? Say it with the name, like 'Ramesh limit 1000'.",
        "mr": "कोणाची मर्यादा? नावासह बोला, उदा. 'रमेशची लिमिट 1000'.",
        "bn": "কার সীমা? নাম সহ বলুন, যেমন 'রমেশের লিমিট 1000'।",
        "ta": "யாருடைய வரம்பு? பெயருடன் சொல்லுங்கள், உதா: 'Ramesh limit 1000'."},
    "limit_not_saved": {
        "hi": "ठीक है, नहीं लिखा। लिमिट वैसी ही है।", "en": "Okay, not written. The limit stays as it is.",
        "mr": "ठीक आहे, लिहिले नाही. मर्यादा तशीच आहे.", "bn": "ঠিক আছে, লেখা হয়নি। সীমা আগের মতোই।",
        "ta": "சரி, எழுதவில்லை. வரம்பு அப்படியே உள்ளது."},
    "multi_limit_warn": {
        "hi": "ध्यान दें: 'लिमिट पार' वाला ग्राहक अपनी उधार लिमिट से ऊपर जाएगा। ",
        "en": "Note: the customer marked 'over limit' goes past their credit limit. ",
        "mr": "लक्ष द्या: 'मर्यादा पार' असलेले ग्राहक त्यांच्या उधार मर्यादेच्या वर जातील. ",
        "bn": "খেয়াল করুন: 'সীমা পার' লেখা খদ্দের তাঁর ধারের সীমা ছাড়িয়ে যাবেন। ",
        "ta": "கவனிக்கவும்: 'வரம்பு மீறல்' உள்ள வாடிக்கையாளர் கடன் வரம்பைத் தாண்டுவார். "},
    "limit_which_of": {
        "hi": "इस नाम के {n} खाते हैं: {options}। पहचान के साथ बोलिए, जैसे '{ex} की लिमिट 1000'।",
        "en": "There are {n} accounts with this name: {options}. Say it with the nickname, like '{ex} limit 1000'.",
        "mr": "या नावाची {n} खाती आहेत: {options}. ओळखीसह बोला, उदा. '{ex} ची लिमिट 1000'.",
        "bn": "এই নামে {n}টি খাতা: {options}। পরিচয় সহ বলুন, যেমন '{ex}-এর লিমিট 1000'।",
        "ta": "இந்தப் பெயரில் {n} கணக்குகள்: {options}. அடையாளத்துடன் சொல்லுங்கள், உதா: '{ex} limit 1000'."},
    "multi_limit_tag": {"hi": " (लिमिट पार)", "en": " (over limit)", "mr": " (मर्यादा पार)", "bn": " (সীমা পার)",
                        "ta": " (வரம்பு மீறல்)"},
})

# Khata se poochho (app/poochho.py): answers to questions about the shop. {p} is the period ("इस हफ्ते").
T.update({
    "q_title": {"hi": "{p}", "en": "{p}", "mr": "{p}", "bn": "{p}", "ta": "{p}"},
    "q_title_bal": {"hi": "सबसे ज़्यादा बाकी", "en": "Highest dues", "mr": "सर्वात जास्त बाकी", "bn": "সবচেয়ে বেশি বাকি",
                    "ta": "அதிக மீதி"},
    "q_given_total": {
        "hi": "{p} कुल {amt} उधार दिया गया ({n} एंट्री)।", "en": "{p}: {amt} given on credit ({n} entries).",
        "mr": "{p} एकूण {amt} उधार दिले ({n} नोंदी).", "bn": "{p} মোট {amt} ধার দেওয়া হয়েছে ({n}টি এন্ট্রি)।",
        "ta": "{p} மொத்தம் {amt} கடன் கொடுத்தீர்கள் ({n} பதிவுகள்)."},
    "q_recv_total": {
        "hi": "{p} कुल {amt} जमा हुए ({n} बार)।", "en": "{p}: {amt} received ({n} payments).",
        "mr": "{p} एकूण {amt} जमा झाले ({n} वेळा).", "bn": "{p} মোট {amt} জমা হয়েছে ({n} বার)।",
        "ta": "{p} மொத்தம் {amt} வரவு ({n} முறை)."},
    "q_sales_total": {
        "hi": "{p} कुल बिक्री {amt} ({n} बिल)।", "en": "{p}: sales {amt} ({n} sales).",
        "mr": "{p} एकूण विक्री {amt} ({n} बिले).", "bn": "{p} মোট বিক্রি {amt} ({n}টি বিল)।",
        "ta": "{p} மொத்த விற்பனை {amt} ({n} பில்)."},
    "q_given_cust": {
        "hi": "{p} {name} ने {amt} का उधार लिया ({n} बार)।", "en": "{p}: {name} took {amt} on credit ({n} times).",
        "mr": "{p} {name} यांनी {amt} उधार घेतले ({n} वेळा).", "bn": "{p} {name} {amt} ধার নিয়েছেন ({n} বার)।",
        "ta": "{p} {name} {amt} கடன் வாங்கினார் ({n} முறை)."},
    "q_recv_cust": {
        "hi": "{p} {name} ने {amt} जमा किए ({n} बार)।", "en": "{p}: {name} paid {amt} ({n} times).",
        "mr": "{p} {name} यांनी {amt} जमा केले ({n} वेळा).", "bn": "{p} {name} {amt} জমা দিয়েছেন ({n} বার)।",
        "ta": "{p} {name} {amt} கொடுத்தார் ({n} முறை)."},
    "q_zero": {
        "hi": "{p} {what}: कुछ नहीं।", "en": "{p}: no {what}.", "mr": "{p} {what}: काही नाही.",
        "bn": "{p} {what}: কিছু নেই।", "ta": "{p} {what}: எதுவும் இல்லை."},
    "q_zero_cust": {
        "hi": "{p} {name} का {what}: कुछ नहीं।", "en": "{p}: no {what} for {name}.",
        "mr": "{p} {name} यांचे {what}: काही नाही.", "bn": "{p} {name}-এর {what}: কিছু নেই।",
        "ta": "{p} {name}: {what} எதுவும் இல்லை."},
    "q_item": {
        "hi": "{p} {item} की बिक्री: {qty}, कुल {amt}।", "en": "{p}: {item} sold {qty}, worth {amt}.",
        "mr": "{p} {item}: विक्री {qty}, एकूण {amt}.", "bn": "{p} {item} বিক্রি: {qty}, মোট {amt}।",
        "ta": "{p} {item} விற்பனை: {qty}, மொத்தம் {amt}."},
    "q_item_zero": {
        "hi": "{p} {item} की कोई बिक्री नहीं।", "en": "{p}: no {item} sold.", "mr": "{p} {item}: विक्री नाही.",
        "bn": "{p} {item} বিক্রি হয়নি।", "ta": "{p} {item} விற்பனை இல்லை."},
    "q_top_given": {
        "hi": "{p} सबसे ज़्यादा उधार {name} ने लिया: {amt}।", "en": "{p}: {name} took the most credit, {amt}.",
        "mr": "{p} सर्वात जास्त उधार {name} यांनी घेतले: {amt}.", "bn": "{p} সবচেয়ে বেশি ধার নিয়েছেন {name}: {amt}।",
        "ta": "{p} அதிக கடன் வாங்கியவர் {name}: {amt}."},
    "q_top_recv": {
        "hi": "{p} सबसे ज़्यादा जमा {name} ने किए: {amt}।", "en": "{p}: {name} paid the most, {amt}.",
        "mr": "{p} सर्वात जास्त जमा {name} यांनी केले: {amt}.", "bn": "{p} সবচেয়ে বেশি জমা দিয়েছেন {name}: {amt}।",
        "ta": "{p} அதிகம் கொடுத்தவர் {name}: {amt}."},
    "q_top_bal": {
        "hi": "सबसे ज़्यादा बाकी {name} का है: {amt}।", "en": "{name} owes the most: {amt}.",
        "mr": "सर्वात जास्त बाकी {name} यांचे आहे: {amt}.", "bn": "সবচেয়ে বেশি বাকি {name}-এর: {amt}।",
        "ta": "அதிக மீதி {name}: {amt}."},
    "q_rank_bal": {
        "hi": "बाकी में नंबर {n} पर {name} हैं: {amt}।", "en": "Number {n} on the dues list is {name}: {amt}.",
        "mr": "बाकीमध्ये क्रमांक {n} वर {name}: {amt}.", "bn": "বাকির তালিকায় {n} নম্বরে {name}: {amt}।",
        "ta": "மீதி பட்டியலில் {n}வது {name}: {amt}."},
    "q_top_item": {
        "hi": "{p} सबसे ज़्यादा बिका: {item}, {amt}।", "en": "{p}: best seller {item}, {amt}.",
        "mr": "{p} सर्वात जास्त विकले: {item}, {amt}.", "bn": "{p} সবচেয়ে বেশি বিক্রি: {item}, {amt}।",
        "ta": "{p} அதிகம் விற்றது: {item}, {amt}."},
    "q_expenses": {
        "hi": "{p} कुल खर्चा {amt}।", "en": "{p}: expenses {amt}.", "mr": "{p} एकूण खर्च {amt}.",
        "bn": "{p} মোট খরচ {amt}।", "ta": "{p} மொத்த செலவு {amt}."},
    "q_count": {
        "hi": "कुल {n} ग्राहक हैं, {m} पर उधार बाकी है।", "en": "You have {n} customers; {m} owe money.",
        "mr": "एकूण {n} ग्राहक आहेत, {m} जणांचे उधार बाकी आहे.", "bn": "মোট {n} জন খদ্দের, {m} জনের বাকি আছে।",
        "ta": "மொத்தம் {n} வாடிக்கையாளர்கள், {m} பேருக்கு மீதி உள்ளது."},
})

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


# A balance sentence ("X का अब {bal} बाकी है") reads wrong when the balance is an advance:
# "₹100 एडवांस बाकी". The shop is holding the customer's money, so say "जमा" (deposited) instead.
ADVANCE_FIX = {
    "hi": [(re.compile(r"एडवांस बाकी"), "एडवांस जमा")],
    "mr": [(re.compile(r"आगाऊ बाकी"), "आगाऊ जमा")],
    "bn": [(re.compile(r"অগ্রিম বাকি"), "অগ্রিম জমা")],
    "ta": [(re.compile(r"அட்வான்ஸ் மீதி"), "அட்வான்ஸ் உள்ளது")],
    "en": [(re.compile(r"\bowes (.+?) advance\b"), r"has \1 in advance"),
           (re.compile(r"\((.+?) advance due\)"), r"(\1 in advance)")],
}


_MR_JOIN = re.compile(r"([\u0900-\u094F]) (ला|ना|चे|ची|चा|च्या|कडून|कडे|ने)(?=[\s,.?!।]|$)")
_ONE_EN = re.compile(r"\b1 (item|entrie|customer|packet|piece|bottle|box|reminder)s\b")


def _advance_words(text: str, lang: str) -> str:
    for pat, rep in ADVANCE_FIX.get(lang, ()):
        text = pat.sub(rep, text)
    if lang == "mr":       # Marathi joins the ending to a name: "सुनीता ला" -> "सुनीताला" (not to "Ramesh (chai stall) ला")
        text = _MR_JOIN.sub(r"\1\2", text)
    if lang == "en":       # "1 items" -> "1 item", "1 entries" -> "1 entry"
        text = _ONE_EN.sub(lambda m: "1 " + ("entry" if m.group(1) == "entrie" else m.group(1)), text)
        text = latin_display(text)      # a name typed in Hindi ("सुनीता") reads "Sunita" in an English reply
    return text


def render(key: str, lang: str, **ctx) -> dict:
    lang = lang if lang in LANGS else "hi"
    if lang not in T[key]:
        lang = FALLBACK[lang]     # say it in a language we have words for, and tell TTS which one
    tpl = T[key][lang]
    disp = {k: (money(v, lang) if isinstance(v, Money) else v) for k, v in ctx.items()}
    spk = {k: (money(v, lang, speak=True) if isinstance(v, Money) else v) for k, v in ctx.items()}
    return {"text": _advance_words(tpl.format(**disp), lang), "speak": _advance_words(tpl.format(**spk), lang), "lang": lang}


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

T["small_hello"] = {"hi": "नमस्ते! बोलिए, जैसे 'रमेश को 50 उधार' या 'आज की बिक्री'।",
                    "en": "Hello! Just say it, like 'Ramesh 50 credit' or 'today's sales'.",
                    "mr": "नमस्कार! बोला, जसे 'रमेशला 50 उधार'.", "bn": "নমস্কার! বলুন, যেমন 'রমেশকে 50 বাকি'।",
                    "ta": "வணக்கம்! சொல்லுங்க, 'ரமேஷ் 50 கடன்' போல."}
T["small_thanks"] = {"hi": "आपका स्वागत है! और कुछ लिखना हो तो बोलिए।", "en": "You're welcome! Say the next one whenever you're ready.",
                     "mr": "स्वागत आहे! अजून काही असेल तर सांगा.", "bn": "স্বাগত! আর কিছু থাকলে বলুন।",
                     "ta": "நன்றி! அடுத்தது சொல்லுங்க."}
