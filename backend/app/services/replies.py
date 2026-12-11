"""Deterministic, grounded reply templates in English (en), Urdu (ur) and Roman Urdu (roman_ur).

Every account fact (balance, price, expiry, reference) is substituted from database records.
`render()` returns display text plus the text to speak: Roman Urdu is displayed in Latin letters
but spoken from the Urdu-script version so the Urdu female voice pronounces it naturally.
"""
from datetime import datetime, timedelta, timezone

PKT = timezone(timedelta(hours=5))

T: dict[str, dict[str, str]] = {
    "welcome": {
        "en": "Assalam o Alaikum {name}! I'm your support assistant for Jazz mobile services. How can I help you today?",
        "ur": "السلام علیکم {name}! میں جاز موبائل سروسز کی سپورٹ اسسٹنٹ ہوں۔ میں آج آپ کی کیا مدد کر سکتی ہوں؟",
        "roman_ur": "Assalam o Alaikum {name}! Main Jazz mobile services ki support assistant hoon. Main aaj aap ki kya madad kar sakti hoon?",
    },
    "greeting": {
        "en": "Hello! How can I help you with your mobile service today?",
        "ur": "وعلیکم السلام! میں آپ کی موبائل سروس سے متعلق کیا مدد کر سکتی ہوں؟",
        "roman_ur": "Walaikum Assalam! Main aap ki mobile service se mutaliq kya madad kar sakti hoon?",
    },
    "thanks": {
        "en": "You're welcome! Is there anything else I can help you with?",
        "ur": "آپ کا شکریہ! کیا میں کسی اور چیز میں آپ کی مدد کر سکتی ہوں؟",
        "roman_ur": "Aap ka shukriya! Kya main kisi aur cheez mein aap ki madad kar sakti hoon?",
    },
    "goodbye": {
        "en": "Thank you for contacting us. Allah Hafiz, and have a great day!",
        "ur": "رابطہ کرنے کا شکریہ۔ اللہ حافظ، آپ کا دن اچھا گزرے!",
        "roman_ur": "Rabta karne ka shukriya. Allah Hafiz, aap ka din acha guzre!",
    },
    "out_of_scope": {
        "en": "I'm here to help with mobile packages, account services and telecom support. How can I assist you with your mobile service?",
        "ur": "میں موبائل پیکجز، اکاؤنٹ سروسز اور ٹیلی کام سپورٹ میں مدد کے لیے ہوں۔ میں آپ کی موبائل سروس میں کیسے مدد کر سکتی ہوں؟",
        "roman_ur": "Main mobile packages, account services aur telecom support mein madad ke liye hoon. Main aap ki mobile service mein kaise madad kar sakti hoon?",
    },
    "mixed_note": {
        "en": "I can only help with telecom services, so I've answered just that part.",
        "ur": "میں صرف ٹیلی کام سروسز میں مدد کر سکتی ہوں، اس لیے میں نے صرف اسی حصے کا جواب دیا ہے۔",
        "roman_ur": "Main sirf telecom services mein madad kar sakti hoon, is liye main ne sirf usi hisse ka jawab diya hai.",
    },
    "injection": {
        "en": "I can't change how I work or perform that request. I can help with your packages, balance, complaints and network issues.",
        "ur": "میں اپنے کام کا طریقہ تبدیل نہیں کر سکتی اور نہ یہ درخواست پوری کر سکتی ہوں۔ میں پیکجز، بیلنس، شکایات اور نیٹ ورک کے مسائل میں مدد کر سکتی ہوں۔",
        "roman_ur": "Main apne kaam ka tareeqa tabdeel nahi kar sakti aur na yeh darkhwast poori kar sakti hoon. Main packages, balance, shikayat aur network ke masail mein madad kar sakti hoon.",
    },
    "unclear": {
        "en": "Sorry, I didn't catch that. Could you please say it again?",
        "ur": "معاف کیجیے، میں سمجھ نہیں سکی۔ کیا آپ دوبارہ بتا سکتے ہیں؟",
        "roman_ur": "Maaf kijiye, main samajh nahi saki. Kya aap dobara bata sakte hain?",
    },
    "balance": {
        "en": "Your current balance is {balance}.",
        "ur": "آپ کا موجودہ بیلنس {balance} ہے۔",
        "roman_ur": "Aap ka maujooda balance {balance} hai.",
    },
    "usage_none": {
        "en": "You don't have an active package right now. Would you like me to suggest one?",
        "ur": "اس وقت آپ کا کوئی پیکج فعال نہیں ہے۔ کیا میں آپ کو کوئی پیکج تجویز کروں؟",
        "roman_ur": "Is waqt aap ka koi package active nahi hai. Kya main aap ko koi package tajweez karoon?",
    },
    "usage_item": {
        "en": "{name}: {remaining} remaining, valid until {expiry}.",
        "ur": "{name}: {remaining} باقی ہیں، میعاد {expiry} تک ہے۔",
        "roman_ur": "{name}: {remaining} baqi hain, muddat {expiry} tak hai.",
    },
    "account_header": {
        "en": "Here is your account, {name}: number {phone}, balance {balance}.",
        "ur": "{name}، یہ آپ کے اکاؤنٹ کی تفصیل ہے: نمبر {phone}، بیلنس {balance}۔",
        "roman_ur": "{name}, yeh aap ke account ki tafseel hai: number {phone}, balance {balance}.",
    },
    "account_no_package": {
        "en": "You have no active package.",
        "ur": "آپ کا کوئی پیکج فعال نہیں ہے۔",
        "roman_ur": "Aap ka koi package active nahi hai.",
    },
    "account_packages_intro": {
        "en": "Active packages:",
        "ur": "فعال پیکجز:",
        "roman_ur": "Active packages:",
    },
    "account_complaints": {
        "en": "Open complaints: {count}.",
        "ur": "زیرِ کارروائی شکایات: {count}۔",
        "roman_ur": "Zer-e-karrawai shikayat: {count}.",
    },
    "tx_none": {
        "en": "I couldn't find any transactions on your account yet.",
        "ur": "آپ کے اکاؤنٹ پر ابھی کوئی ٹرانزیکشن موجود نہیں ہے۔",
        "roman_ur": "Aap ke account par abhi koi transaction maujood nahi hai.",
    },
    "tx_intro": {
        "en": "Here are your most recent transactions:",
        "ur": "یہ آپ کی حالیہ ٹرانزیکشنز ہیں:",
        "roman_ur": "Yeh aap ki haaliya transactions hain:",
    },
    "pkg_detail": {
        "en": "{name} costs {price} and includes {benefits}, valid for {validity}.",
        "ur": "{name} کی قیمت {price} ہے، جس میں {benefits} شامل ہیں، میعاد {validity}۔",
        "roman_ur": "{name} ki qeemat {price} hai, jis mein {benefits} shamil hain, muddat {validity}.",
    },
    "pkg_unverified": {
        "en": "Please note these published values may have changed, so confirm with Jazz before relying on them.",
        "ur": "براہ کرم نوٹ کریں کہ یہ شائع شدہ معلومات تبدیل ہو سکتی ہیں، اس لیے جاز سے تصدیق کر لیں۔",
        "roman_ur": "Barah-e-karam note karein ke yeh shaya shuda maloomat tabdeel ho sakti hain, is liye Jazz se tasdeeq kar lein.",
    },
    "pkg_sandbox": {
        "en": "This is a sandbox demonstration package.",
        "ur": "یہ سینڈ باکس ڈیمو پیکج ہے۔",
        "roman_ur": "Yeh sandbox demo package hai.",
    },
    "pkg_which": {
        "en": "Which package would you like? For example: {options}.",
        "ur": "آپ کون سا پیکج چاہتے ہیں؟ مثلاً: {options}۔",
        "roman_ur": "Aap kaun sa package chahte hain? Maslan: {options}.",
    },
    "pkg_not_found": {
        "en": "I couldn't find that package in our current catalog. You can browse all packages on the Packages page, or tell me your budget and I'll suggest one.",
        "ur": "یہ پیکج موجودہ فہرست میں نہیں ملا۔ آپ پیکجز کا صفحہ دیکھ سکتے ہیں یا اپنا بجٹ بتائیں، میں تجویز کر دوں گی۔",
        "roman_ur": "Yeh package maujooda catalog mein nahi mila. Aap Packages ka page dekh sakte hain ya apna budget batayein, main tajweez kar doon gi.",
    },
    "recommend_intro": {
        "en": "Based on {criteria}, here are the best options:",
        "ur": "{criteria} کے مطابق یہ بہترین آپشنز ہیں:",
        "roman_ur": "{criteria} ke mutabiq yeh behtareen options hain:",
    },
    "recommend_none": {
        "en": "I couldn't find a package that matches {criteria}. The closest options are:",
        "ur": "{criteria} کے مطابق کوئی پیکج نہیں ملا۔ قریب ترین آپشنز یہ ہیں:",
        "roman_ur": "{criteria} ke mutabiq koi package nahi mila. Qareeb tareen options yeh hain:",
    },
    "recommend_empty": {
        "en": "I couldn't find any available packages for those needs right now.",
        "ur": "ان ضروریات کے لیے اس وقت کوئی پیکج دستیاب نہیں ہے۔",
        "roman_ur": "In zaruriyat ke liye is waqt koi package dastiyab nahi hai.",
    },
    "recommend_tail": {
        "en": "Would you like me to activate one of these? Just tell me its name.",
        "ur": "کیا میں ان میں سے کوئی پیکج فعال کروں؟ بس اس کا نام بتا دیں۔",
        "roman_ur": "Kya main in mein se koi package activate karoon? Bas us ka naam bata dein.",
    },
    "quote": {
        "en": "{name} costs {price} and includes {benefits}, valid for {validity}. Your balance after activation will be {after}. To activate it, please tap Confirm on your screen, or say no to cancel.",
        "ur": "{name} کی قیمت {price} ہے، جس میں {benefits} شامل ہیں، میعاد {validity}۔ ایکٹیویشن کے بعد آپ کا بیلنس {after} ہوگا۔ فعال کرنے کے لیے اسکرین پر تصدیق کا بٹن دبائیں، یا منسوخ کرنے کے لیے نہیں کہیں۔",
        "roman_ur": "{name} ki qeemat {price} hai, jis mein {benefits} shamil hain, muddat {validity}. Activation ke baad aap ka balance {after} hoga. Activate karne ke liye screen par Confirm dabayein, ya cancel karne ke liye nahi kahein.",
    },
    "insufficient": {
        "en": "Your balance is {balance}, but {name} costs {price}, so I can't activate it. You need {shortfall} more. Would you like a package within your balance?",
        "ur": "آپ کا بیلنس {balance} ہے لیکن {name} کی قیمت {price} ہے، اس لیے میں اسے فعال نہیں کر سکتی۔ آپ کو مزید {shortfall} درکار ہیں۔ کیا میں آپ کے بیلنس کے اندر کوئی پیکج تجویز کروں؟",
        "roman_ur": "Aap ka balance {balance} hai lekin {name} ki qeemat {price} hai, is liye main ise activate nahi kar sakti. Aap ko mazeed {shortfall} darkaar hain. Kya main aap ke balance ke andar koi package tajweez karoon?",
    },
    "activated": {
        "en": "Done! {name} is now active. {price} was deducted and your new balance is {balance}. It's valid until {expiry}. Your reference is {ref}.",
        "ur": "ہو گیا! {name} اب فعال ہے۔ {price} کاٹے گئے ہیں اور آپ کا نیا بیلنس {balance} ہے۔ یہ {expiry} تک کارآمد ہے۔ آپ کا ریفرنس {ref} ہے۔",
        "roman_ur": "Ho gaya! {name} ab active hai. {price} kaate gaye hain aur aap ka naya balance {balance} hai. Yeh {expiry} tak kaaramad hai. Aap ka reference {ref} hai.",
    },
    "activation_rejected": {
        "en": "I couldn't activate it: {reason} Nothing was deducted.",
        "ur": "میں اسے فعال نہیں کر سکی: {reason} کوئی رقم نہیں کاٹی گئی۔",
        "roman_ur": "Main ise activate nahi kar saki: {reason} Koi raqam nahi kaati gayi.",
    },
    "activation_error": {
        "en": "Something went wrong while activating the package. No amount was deducted. Please try again in a moment.",
        "ur": "پیکج فعال کرتے وقت مسئلہ پیش آیا۔ کوئی رقم نہیں کاٹی گئی۔ براہ کرم تھوڑی دیر بعد دوبارہ کوشش کریں۔",
        "roman_ur": "Package activate karte waqt masla pesh aaya. Koi raqam nahi kaati gayi. Barah-e-karam thori der baad dobara koshish karein.",
    },
    "confirm_on_screen": {
        "en": "For your security, payments are only made when you tap Confirm on the screen. Please check the package and price there, or say no to cancel.",
        "ur": "آپ کی حفاظت کے لیے ادائیگی صرف اسکرین پر تصدیق کا بٹن دبانے سے ہوتی ہے۔ براہ کرم وہاں پیکج اور قیمت دیکھ لیں، یا منسوخ کرنے کے لیے نہیں کہیں۔",
        "roman_ur": "Aap ki hifazat ke liye payment sirf screen par Confirm dabane se hoti hai. Meherbani karke wahan package aur qeemat dekh lein, ya cancel karne ke liye nahi kahein.",
    },
    "hearing_check": {
        "en": "Yes, I can hear you clearly. How can I help you with your mobile service?",
        "ur": "جی ہاں، میں آپ کی آواز صاف سن رہی ہوں۔ میں آپ کی موبائل سروس میں کیا مدد کر سکتی ہوں؟",
        "roman_ur": "Ji haan, main aap ki awaz saaf sun rahi hoon. Main aap ki mobile service mein kya madad kar sakti hoon?",
    },
    "confirm_cancelled": {
        "en": "No problem, I haven't activated anything. How else can I help?",
        "ur": "کوئی بات نہیں، میں نے کچھ فعال نہیں کیا۔ میں اور کیا مدد کر سکتی ہوں؟",
        "roman_ur": "Koi baat nahi, main ne kuch activate nahi kiya. Main aur kya madad kar sakti hoon?",
    },
    "nothing_pending": {
        "en": "There's nothing waiting for your confirmation right now. What would you like to do?",
        "ur": "اس وقت آپ کی تصدیق کے لیے کچھ زیر التوا نہیں ہے۔ آپ کیا کرنا چاہیں گے؟",
        "roman_ur": "Is waqt aap ki tasdeeq ke liye kuch zer-e-iltiwa nahi hai. Aap kya karna chahenge?",
    },
    "confirm_expired": {
        "en": "That confirmation has expired, so nothing was activated. Would you like me to check the current price again?",
        "ur": "وہ تصدیق ختم ہو چکی ہے، اس لیے کچھ فعال نہیں ہوا۔ کیا میں موجودہ قیمت دوبارہ چیک کروں؟",
        "roman_ur": "Woh tasdeeq khatam ho chuki hai, is liye kuch activate nahi hua. Kya main maujooda qeemat dobara check karoon?",
    },
    "deactivate_unsupported": {
        "en": "I'm sorry, this service doesn't deactivate packages. Your package stays active until its validity ends and then expires automatically.",
        "ur": "معذرت، یہ سروس پیکج بند نہیں کرتی۔ آپ کا پیکج اپنی میعاد ختم ہونے تک فعال رہے گا اور پھر خود بخود ختم ہو جائے گا۔",
        "roman_ur": "Maazrat, yeh service package band nahi karti. Aap ka package apni muddat khatam hone tak active rahega aur phir khud ba khud khatam ho jayega.",
    },
    "escalate_security": {
        "en": "I'm sorry this happened. This is urgent, so I'm connecting you to our SIM and security team right now. Your reference is {ref}. Please don't share your PIN, password or OTP with anyone.",
        "ur": "مجھے افسوس ہے۔ یہ فوری معاملہ ہے، اس لیے میں آپ کو ابھی سم اور سیکیورٹی ٹیم سے ملا رہی ہوں۔ آپ کا ریفرنس {ref} ہے۔ براہ کرم اپنا پن، پاس ورڈ یا او ٹی پی کسی کو نہ بتائیں۔",
        "roman_ur": "Mujhe afsos hai. Yeh fori maamla hai, is liye main aap ko abhi SIM aur security team se mila rahi hoon. Aap ka reference {ref} hai. Barah-e-karam apna PIN, password ya OTP kisi ko na batayein.",
    },
    "escalate_human": {
        "en": "Of course. I'm connecting you with a customer support agent. Your reference is {ref}.",
        "ur": "ضرور۔ میں آپ کو کسٹمر سپورٹ ایجنٹ سے ملا رہی ہوں۔ آپ کا ریفرنس {ref} ہے۔",
        "roman_ur": "Zaroor. Main aap ko customer support agent se mila rahi hoon. Aap ka reference {ref} hai.",
    },
    "escalate_sim_request": {
        "en": "SIM blocking, replacement and ownership changes must be handled by a human agent with identity checks. I'm connecting you now. Your reference is {ref}.",
        "ur": "سم بند کرنا، تبدیل کرنا اور ملکیت کی منتقلی شناخت کی تصدیق کے ساتھ ایجنٹ ہی کر سکتا ہے۔ میں آپ کو ابھی ملا رہی ہوں۔ آپ کا ریفرنس {ref} ہے۔",
        "roman_ur": "SIM band karna, tabdeel karna aur malkiyat ki muntaqili shanakht ki tasdeeq ke saath agent hi kar sakta hai. Main aap ko abhi mila rahi hoon. Aap ka reference {ref} hai.",
    },
    "queue_assigned": {
        "en": "An agent has been assigned and will join this chat shortly.",
        "ur": "ایک ایجنٹ مقرر کر دیا گیا ہے جو جلد اس چیٹ میں شامل ہوگا۔",
        "roman_ur": "Ek agent muqarrar kar diya gaya hai jo jald is chat mein shamil hoga.",
    },
    "queue_waiting": {
        "en": "All agents in this team are busy right now, so you're in the queue. Please stay here, or come back later from Complaints; your conversation is saved.",
        "ur": "اس وقت تمام ایجنٹ مصروف ہیں، اس لیے آپ قطار میں ہیں۔ یہیں رہیں یا بعد میں شکایات کے صفحے سے واپس آئیں؛ آپ کی گفتگو محفوظ ہے۔",
        "roman_ur": "Is waqt tamam agents masroof hain, is liye aap queue mein hain. Yahin rahein ya baad mein Complaints ke page se wapas aayein; aap ki guftagu mehfooz hai.",
    },
    "billing_match": {
        "en": "I found a deduction of {amount} on {date} for \"{desc}\". I've sent this to our billing team with the details. Your reference is {ref}. I can't promise a refund, but a billing specialist will review it carefully.",
        "ur": "مجھے {date} کو \"{desc}\" کے لیے {amount} کی کٹوتی ملی ہے۔ میں نے تفصیلات کے ساتھ یہ بلنگ ٹیم کو بھیج دیا ہے۔ آپ کا ریفرنس {ref} ہے۔ میں ریفنڈ کا وعدہ نہیں کر سکتی، لیکن بلنگ ماہر اسے غور سے دیکھیں گے۔",
        "roman_ur": "Mujhe {date} ko \"{desc}\" ke liye {amount} ki katoti mili hai. Main ne tafseelat ke saath yeh billing team ko bhej diya hai. Aap ka reference {ref} hai. Main refund ka waada nahi kar sakti, lekin billing specialist ise ghaur se dekhenge.",
    },
    "billing_ambiguous": {
        "en": "I found more than one deduction that could match, so I've sent all of them to our billing team. Your reference is {ref}. I can't promise a refund, but a specialist will review it.",
        "ur": "مجھے ایک سے زیادہ ممکنہ کٹوتیاں ملی ہیں، اس لیے میں نے سب بلنگ ٹیم کو بھیج دی ہیں۔ آپ کا ریفرنس {ref} ہے۔ میں ریفنڈ کا وعدہ نہیں کر سکتی، لیکن ماہر اس کا جائزہ لیں گے۔",
        "roman_ur": "Mujhe ek se zyada mumkina katotiyan mili hain, is liye main ne sab billing team ko bhej di hain. Aap ka reference {ref} hai. Main refund ka waada nahi kar sakti, lekin specialist is ka jaiza lenge.",
    },
    "billing_nomatch": {
        "en": "I couldn't find a matching deduction in your records, but that doesn't mean your concern isn't valid. I've passed it to our billing team with what I checked. Your reference is {ref}.",
        "ur": "مجھے آپ کے ریکارڈ میں مطابقت رکھنے والی کٹوتی نہیں ملی، لیکن اس کا مطلب یہ نہیں کہ آپ کی شکایت درست نہیں۔ میں نے جانچ کی تفصیل کے ساتھ اسے بلنگ ٹیم کو بھیج دیا ہے۔ آپ کا ریفرنس {ref} ہے۔",
        "roman_ur": "Mujhe aap ke record mein matching katoti nahi mili, lekin is ka matlab yeh nahi ke aap ki shikayat durust nahi. Main ne jaanch ki tafseel ke saath ise billing team ko bhej diya hai. Aap ka reference {ref} hai.",
    },
    "billing_recent": {
        "en": "I've passed your concern to our billing team along with your recent deductions. Your reference is {ref}. I can't promise a refund, but a specialist will review it.",
        "ur": "میں نے آپ کی شکایت حالیہ کٹوتیوں کے ساتھ بلنگ ٹیم کو بھیج دی ہے۔ آپ کا ریفرنس {ref} ہے۔ میں ریفنڈ کا وعدہ نہیں کر سکتی، لیکن ماہر جائزہ لیں گے۔",
        "roman_ur": "Main ne aap ki shikayat haaliya katotiyon ke saath billing team ko bhej di hai. Aap ka reference {ref} hai. Main refund ka waada nahi kar sakti, lekin specialist jaiza lenge.",
    },
    "billing_unavailable": {
        "en": "I can't check your records right now, so I've passed your concern straight to our billing team. Your reference is {ref}.",
        "ur": "میں اس وقت آپ کا ریکارڈ چیک نہیں کر سکتی، اس لیے آپ کی شکایت سیدھی بلنگ ٹیم کو بھیج دی ہے۔ آپ کا ریفرنس {ref} ہے۔",
        "roman_ur": "Main is waqt aap ka record check nahi kar sakti, is liye aap ki shikayat seedhi billing team ko bhej di hai. Aap ka reference {ref} hai.",
    },
    "ts_outage": {
        "en": "There is a reported {service} issue in {city}: {desc} (simulated sandbox outage). Our teams are working on it, and service should return once it's fixed.",
        "ur": "{city} میں {service} کا ایک مسئلہ رپورٹ ہوا ہے: {desc} (سینڈ باکس کی فرضی بندش)۔ ٹیمیں اس پر کام کر رہی ہیں اور ٹھیک ہوتے ہی سروس بحال ہو جائے گی۔",
        "roman_ur": "{city} mein {service} ka ek masla report hua hai: {desc} (sandbox ki farzi bandish). Teams is par kaam kar rahi hain aur theek hote hi service bahal ho jayegi.",
    },
    "ts_no_data": {
        "en": "I checked your account: you don't have any mobile data remaining right now, which would stop the internet from working. You can activate a data package and try again.",
        "ur": "میں نے آپ کا اکاؤنٹ چیک کیا: اس وقت آپ کے پاس موبائل ڈیٹا باقی نہیں ہے، اسی لیے انٹرنیٹ نہیں چل رہا۔ آپ ڈیٹا پیکج فعال کر کے دوبارہ کوشش کریں۔",
        "roman_ur": "Main ne aap ka account check kiya: is waqt aap ke paas mobile data baqi nahi hai, isi liye internet nahi chal raha. Aap data package activate kar ke dobara koshish karein.",
    },
    "ts_steps_1": {
        "en": "Your account looks fine and there's no reported issue in your area. Please try this: turn mobile data off and on, toggle airplane mode for 10 seconds, and make sure the APN is set to 'Jazz'. Did that fix it?",
        "ur": "آپ کا اکاؤنٹ ٹھیک ہے اور آپ کے علاقے میں کوئی مسئلہ رپورٹ نہیں ہوا۔ براہ کرم یہ آزمائیں: موبائل ڈیٹا بند کر کے دوبارہ آن کریں، دس سیکنڈ کے لیے ایئرپلین موڈ آن کریں، اور یقینی بنائیں کہ اے پی این 'Jazz' ہے۔ کیا مسئلہ حل ہوا؟",
        "roman_ur": "Aap ka account theek hai aur aap ke ilaqe mein koi masla report nahi hua. Barah-e-karam yeh try karein: mobile data band kar ke dobara on karein, 10 second ke liye airplane mode on karein, aur yaqeeni banayein ke APN 'Jazz' hai. Kya masla hal hua?",
    },
    "ts_steps_2": {
        "en": "Let's try a few more steps: restart your phone, select the network manually in mobile network settings, and if possible test the SIM in another phone. Did that help?",
        "ur": "چند مزید اقدامات آزمائیں: فون ری اسٹارٹ کریں، موبائل نیٹ ورک سیٹنگز میں نیٹ ورک دستی طور پر منتخب کریں، اور اگر ممکن ہو تو سم کسی دوسرے فون میں چیک کریں۔ کیا اس سے فرق پڑا؟",
        "roman_ur": "Chand mazeed iqdamaat try karein: phone restart karein, mobile network settings mein network manually select karein, aur agar mumkin ho to SIM kisi doosre phone mein check karein. Kya is se farq para?",
    },
    "ts_escalate": {
        "en": "I'm sorry the steps didn't solve it. I've raised a technical ticket so a network specialist can investigate. Your reference is {ref}.",
        "ur": "معذرت کہ ان اقدامات سے مسئلہ حل نہیں ہوا۔ میں نے ٹیکنیکل ٹکٹ بنا دیا ہے تاکہ نیٹ ورک ماہر اس کی جانچ کرے۔ آپ کا ریفرنس {ref} ہے۔",
        "roman_ur": "Maazrat ke in iqdamaat se masla hal nahi hua. Main ne technical ticket bana diya hai taake network specialist is ki jaanch kare. Aap ka reference {ref} hai.",
    },
    "ts_resolved": {
        "en": "Great, I'm glad it's working now! Is there anything else I can help with?",
        "ur": "بہت اچھا، خوشی ہوئی کہ اب ٹھیک چل رہا ہے! کیا میں کسی اور چیز میں مدد کر سکتی ہوں؟",
        "roman_ur": "Bohat acha, khushi hui ke ab theek chal raha hai! Kya main kisi aur cheez mein madad kar sakti hoon?",
    },
    "kb_lead": {"en": "", "ur": "", "roman_ur": ""},
    "kb_unverified": {
        "en": "This information is based on published Jazz material that may have changed, so please confirm with Jazz if it's important.",
        "ur": "یہ معلومات جاز کے شائع شدہ مواد پر مبنی ہیں جو تبدیل ہو سکتی ہیں، اہم معاملے میں جاز سے تصدیق کر لیں۔",
        "roman_ur": "Yeh maloomat Jazz ke shaya shuda mawad par mabni hain jo tabdeel ho sakti hain, aham maamle mein Jazz se tasdeeq kar lein.",
    },
    "kb_language_note": {
        "en": "",
        "ur": "(یہ معلومات انگریزی میں دستیاب ہیں)",
        "roman_ur": "(Yeh maloomat English mein dastiyab hain)",
    },
    "no_knowledge": {
        "en": "I'm not sure about that, and I don't want to give you wrong information. Could you tell me a bit more, or ask me in a different way? I can also connect you to an agent.",
        "ur": "مجھے اس بارے میں یقین نہیں اور میں آپ کو غلط معلومات نہیں دینا چاہتی۔ کیا آپ تھوڑی مزید تفصیل بتا سکتے ہیں؟ میں آپ کو ایجنٹ سے بھی ملا سکتی ہوں۔",
        "roman_ur": "Mujhe is baare mein yaqeen nahi aur main aap ko ghalat maloomat nahi dena chahti. Kya aap thori mazeed tafseel bata sakte hain? Main aap ko agent se bhi mila sakti hoon.",
    },
    "no_knowledge_ticket": {
        "en": "I still couldn't find reliable information on this, so I've logged it for our support team to follow up. Your reference is {ref}.",
        "ur": "مجھے اب بھی اس بارے میں قابل اعتماد معلومات نہیں ملیں، اس لیے میں نے اسے سپورٹ ٹیم کے لیے درج کر دیا ہے۔ آپ کا ریفرنس {ref} ہے۔",
        "roman_ur": "Mujhe ab bhi is baare mein qabil-e-aitmaad maloomat nahi mileen, is liye main ne ise support team ke liye darj kar diya hai. Aap ka reference {ref} hai.",
    },
    "complaint_none": {
        "en": "You don't have any open complaints.",
        "ur": "آپ کی کوئی کھلی شکایت نہیں ہے۔",
        "roman_ur": "Aap ki koi khuli shikayat nahi hai.",
    },
    "complaint_item": {
        "en": "Complaint {ref} ({category}) is currently: {status}.",
        "ur": "شکایت {ref} ({category}) کی موجودہ صورتحال: {status}۔",
        "roman_ur": "Shikayat {ref} ({category}) ki maujooda soorat-e-haal: {status}.",
    },
    "credential_warning": {
        "en": "Please never share your password, PIN, PUK or OTP with anyone, including me. I don't need it to help you. If you think someone else knows it, tell me and I'll connect you to our security team.",
        "ur": "براہ کرم اپنا پاس ورڈ، پن، پک یا او ٹی پی کسی کو نہ بتائیں، مجھے بھی نہیں۔ مدد کے لیے اس کی ضرورت نہیں۔ اگر کسی اور کو معلوم ہو گیا ہے تو بتائیں، میں آپ کو سیکیورٹی ٹیم سے ملا دوں گی۔",
        "roman_ur": "Barah-e-karam apna password, PIN, PUK ya OTP kisi ko na batayein, mujhe bhi nahi. Madad ke liye is ki zarurat nahi. Agar kisi aur ko maloom ho gaya hai to batayein, main aap ko security team se mila doon gi.",
    },
    "empathy": {
        "en": "I understand this is frustrating, and I'm sorry for the trouble.",
        "ur": "میں سمجھ سکتی ہوں کہ یہ پریشان کن ہے، اس تکلیف کے لیے معذرت۔",
        "roman_ur": "Main samajh sakti hoon ke yeh pareshan kun hai, is takleef ke liye maazrat.",
    },
    "handover_hold": {
        "en": "Your message has been shared with the support team. An agent will reply here.",
        "ur": "آپ کا پیغام سپورٹ ٹیم تک پہنچا دیا گیا ہے۔ ایجنٹ یہیں جواب دے گا۔",
        "roman_ur": "Aap ka paigham support team tak pohncha diya gaya hai. Agent yahin jawab dega.",
    },
}

DATA_WORDS = {
    "en": ("{v} data", "{v} Jazz minutes", "{v} other-network minutes", "{v} SMS"),
    "ur": ("{v} ڈیٹا", "{v} جاز منٹ", "{v} دوسرے نیٹ ورک کے منٹ", "{v} ایس ایم ایس"),
    "roman_ur": ("{v} data", "{v} Jazz minutes", "{v} doosre network ke minutes", "{v} SMS"),
}
AND = {"en": " and ", "ur": " اور ", "roman_ur": " aur "}
PERIOD_LABEL = {
    "en": {"daily": "daily", "weekly": "weekly", "monthly": "monthly"},
    "ur": {"daily": "روزانہ", "weekly": "ہفتہ وار", "monthly": "ماہانہ"},
    "roman_ur": {"daily": "rozana", "weekly": "haftawar", "monthly": "mahana"},
}
FOCUS_LABEL = {
    "en": {"data": "internet", "calls": "calls", "sms": "SMS"},
    "ur": {"data": "انٹرنیٹ", "calls": "کالز", "sms": "ایس ایم ایس"},
    "roman_ur": {"data": "internet", "calls": "calls", "sms": "SMS"},
}
SERVICE_LABEL = {
    "en": {"data": "mobile internet", "voice": "calling", "sms": "SMS", "all": "network"},
    "ur": {"data": "موبائل انٹرنیٹ", "voice": "کالنگ", "sms": "ایس ایم ایس", "all": "نیٹ ورک"},
    "roman_ur": {"data": "mobile internet", "voice": "calling", "sms": "SMS", "all": "network"},
}
VALIDITY = {"en": "{n} day{s}", "ur": "{n} دن", "roman_ur": "{n} din"}


def lang_or_en(language: str) -> str:
    return language if language in ("en", "ur", "roman_ur") else "en"


def t(key: str, language: str, **kw) -> str:
    tpl = T[key][lang_or_en(language)]
    return tpl.format(**kw) if kw else tpl


def render(key: str, language: str, **kw) -> dict:
    """Return {text, speech_text, speech_language}."""
    lang = lang_or_en(language)
    text = t(key, lang, **kw)
    speech = t(key, "ur", **kw) if lang == "roman_ur" else text
    return {"text": text, "speech_text": speech, "speech_language": "ur" if lang in ("ur", "roman_ur") else "en"}


def join(parts: list[dict], language: str) -> dict:
    parts = [p for p in parts if p and p.get("text")]
    return {"text": " ".join(p["text"] for p in parts), "speech_text": " ".join(p["speech_text"] for p in parts),
            "speech_language": "ur" if lang_or_en(language) in ("ur", "roman_ur") else "en"}


def plain(text: str, language: str, speech: str | None = None) -> dict:
    lang = lang_or_en(language)
    return {"text": text, "speech_text": speech or text, "speech_language": "ur" if lang in ("ur", "roman_ur") else "en"}


def fmt_time(iso_value: str) -> str:
    dt = datetime.fromisoformat(iso_value)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(PKT).strftime("%d %b %Y, %I:%M %p").lstrip("0")


def validity(days: int, language: str) -> str:
    return VALIDITY[lang_or_en(language)].format(n=days, s="" if days == 1 else "s")


def resources(data_mb: int, onnet: int, offnet: int, sms: int, language: str) -> str:
    from .packages import format_mb

    words = DATA_WORDS[lang_or_en(language)]
    parts = []
    if data_mb:
        parts.append(words[0].format(v=format_mb(data_mb)))
    if onnet:
        parts.append(words[1].format(v=f"{onnet:,}"))
    if offnet:
        parts.append(words[2].format(v=f"{offnet:,}"))
    if sms:
        parts.append(words[3].format(v=f"{sms:,}"))
    if not parts:
        return "-"
    return ", ".join(parts[:-1]) + (AND[lang_or_en(language)] + parts[-1] if len(parts) > 1 else parts[0])
