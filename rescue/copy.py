"""Approved wording. Each row is English, Hindi, Hinglish and Tamil."""
LANGS = ("en", "hi", "hinglish", "ta")
TEXT = {
    "CUSTOMER_NOT_REACHABLE": (
        "We couldn't reach you for your cash-on-delivery parcel.",
        "आपकी कैश ऑन डिलीवरी के लिए आपसे संपर्क नहीं हो पाया।",
        "Aapke COD parcel ke liye aapse contact nahi ho paaya.",
        "பணம் கொடுத்துப் பெறும் பார்சலுக்கு உங்களைத் தொடர்புகொள்ள முடியவில்லை."),
    "FUTURE_DELIVERY_REQUESTED": (
        "You asked for a later delivery.", "आपने बाद में डिलीवरी चाही थी।",
        "Aapne baad mein delivery maangi thi.", "பிறகு டெலிவரி செய்யச் சொன்னீர்கள்."),
    "ADDRESS_ISSUE": (
        "We couldn't locate your address.", "हमें आपका पता नहीं मिला।",
        "Aapka address nahi mila.", "உங்கள் முகவரியைக் கண்டுபிடிக்க முடியவில்லை."),
    "CUSTOMER_REFUSED": (
        "Our courier recorded a refusal. Would you like another attempt or a return?",
        "कूरियर ने इनकार दर्ज किया है। दोबारा डिलीवरी चाहिए या वापसी?",
        "Courier ne refusal likha hai. Dobara delivery chahiye ya return?",
        "பார்சலை மறுத்ததாகப் பதிவாகியுள்ளது. மீண்டும் அனுப்பவா அல்லது திருப்பி அனுப்பவா?"),
    "COD_NOT_READY": (
        "Cash wasn't ready at delivery. Would you like another slot or to request prepaid? Never share payment details.",
        "डिलीवरी पर नकद तैयार नहीं था। नया समय चाहिए या प्रीपेड अनुरोध? भुगतान की जानकारी न भेजें।",
        "Cash ready nahi tha. Naya slot chahiye ya prepaid request? Payment details mat bhejiye.",
        "டெலிவரியின்போது பணம் தயாராக இல்லை. வேறு நேரமா அல்லது முன்பணம் செலுத்தக் கோரிக்கையா? பண விவரங்களை அனுப்ப வேண்டாம்."),
    "slot": (
        "Choose morning, afternoon or evening from today through three days ahead, except Sunday. Send a date and slot, e.g. YYYY-MM-DD morning.",
        "आज से तीन दिन आगे तक, रविवार छोड़कर, तारीख और सुबह, दोपहर या शाम बताएं।",
        "Aaj se agle 3 din tak, Sunday chhodkar, date aur subah, dopahar ya shaam bataiye.",
        "இன்று முதல் அடுத்த 3 நாட்களில் ஞாயிறு தவிர தேதி, காலை, மதியம் அல்லது மாலை என்று சொல்லுங்கள்."),
    "address": (
        "Please send house number and street, nearby landmark and six-digit pincode.",
        "मकान नंबर और गली, पास की कोई निशानी और छह अंकों का पिनकोड भेजें।",
        "House number aur street, paas ka landmark aur 6 digit pincode bhejiye.",
        "வீட்டு எண், தெரு, அருகிலுள்ள அடையாளம் மற்றும் ஆறு இலக்க அஞ்சல் குறியீட்டை அனுப்புங்கள்."),
    "pin": (
        "I can't use that pincode. Please send a serviceable six-digit pincode.",
        "यह पिनकोड मान्य नहीं है। सेवा वाला छह अंकों का पिनकोड भेजें।",
        "Yeh pincode valid nahi hai. Service wala 6 digit pincode bhejiye.",
        "இந்த அஞ்சல் குறியீட்டைப் பயன்படுத்த முடியவில்லை. சேவை உள்ள ஆறு இலக்கக் குறியீட்டை அனுப்புங்கள்."),
    "ask_reattempt": (
        "Re-attempt on {date} {slot} IST? Reply YES to confirm or send a different date and slot.",
        "{date} {slot} (IST) फिर से डिलीवरी करें? हाँ लिखें या नया समय भेजें।",
        "{date} {slot} IST dobara delivery karein? Haan likhiye ya naya slot bhejiye.",
        "{date} {slot} (IST) மீண்டும் அனுப்பவா? ஆம் என்று சொல்லுங்கள் அல்லது புதிய நேரத்தை அனுப்புங்கள்."),
    "ask_address_update": (
        "Use {address} for delivery? Reply YES to confirm or send a correction.",
        "डिलीवरी का पता {address} रखें? हाँ लिखें या सुधार भेजें।",
        "{address} par delivery karein? Haan likhiye ya correction bhejiye.",
        "{address} என்ற முகவரிக்கு அனுப்பவா? ஆம் அல்லது திருத்தம் அனுப்புங்கள்."),
    "ask_rto": (
        "Should we return this parcel to the sender? Reply YES to confirm.",
        "क्या पार्सल वापस भेजें? पुष्टि के लिए हाँ लिखें।",
        "Parcel wapas bhejein? Confirm karne ke liye haan likhiye.",
        "பார்சலை அனுப்பியவருக்குத் திருப்பி அனுப்பவா? உறுதி செய்ய ஆம் என்று சொல்லுங்கள்."),
    "ask_prepaid": (
        "Switch this parcel to prepaid? Reply YES to confirm. Never share payment details.",
        "इस पार्सल को प्रीपेड करें? हाँ लिखें। भुगतान की जानकारी न भेजें।",
        "Prepaid mein switch karein? Haan likhiye. Payment details mat bhejiye.",
        "முன்பணம் செலுத்தும் முறைக்கு மாற்றவா? ஆம் எனச் சொல்லுங்கள். பண விவரங்களைப் பகிர வேண்டாம்."),
    "prepaid": (
        "A prepaid payment link was sent. Payment is still pending.",
        "प्रीपेड भुगतान का लिंक भेज दिया गया है। भुगतान अभी बाकी है।",
        "Prepaid link bhej diya hai. Payment abhi pending hai.",
        "முன்பணம் செலுத்தும் இணைப்பு அனுப்பப்பட்டது. கட்டணம் இன்னும் நிலுவையில் உள்ளது."),
    "reattempt": (
        "Re-attempt booked for {date} {slot} IST.", "दोबारा डिलीवरी {date} {slot} (IST) के लिए तय हुई।",
        "{date} {slot} IST ki delivery book ho gayi.", "{date} {slot} (IST) மீண்டும் டெலிவரி செய்யப் பதிவு செய்யப்பட்டது."),
    "address_update": ("Your delivery address is updated.", "आपका पता बदल दिया गया है।",
                       "Address update ho gaya hai.", "முகவரி புதுப்பிக்கப்பட்டது."),
    "rto": ("Return to sender is confirmed.", "वापसी की पुष्टि हो गई है।",
            "Return confirm ho gaya hai.", "திருப்பி அனுப்புவது உறுதி செய்யப்பட்டது."),
    "close": ("Sorry for the trouble. I'll close this chat. The delivery desk can help if needed.",
              "परेशानी के लिए खेद है। बातचीत यहीं समाप्त करते हैं। जरूरत पर टीम मदद कर सकती है।",
              "Takleef ke liye sorry. Chat yahin band karte hain. Team se madad le sakte hain.",
              "சிரமத்திற்கு மன்னிக்கவும். உரையாடலை முடிக்கிறேன். தேவைப்பட்டால் குழுவை அணுகலாம்."),
    "redirect": ("I can help with this parcel. Would you like a new slot, an address correction or a return?",
                 "मैं पार्सल में मदद कर सकता हूँ। नया समय, पता बदलना या वापसी?",
                 "Parcel ke liye naya slot, address change ya return chahiye?",
                 "பார்சலுக்கு வேறு நேரம், முகவரி மாற்றம் அல்லது திருப்பி அனுப்புதல் வேண்டுமா?"),
    "private": ("Please keep payment and contact details private. How can I help with delivery?",
                "भुगतान और संपर्क की जानकारी न भेजें। डिलीवरी में क्या मदद चाहिए?",
                "Payment aur contact details mat bhejiye. Delivery mein kya madad chahiye?",
                "பணம் மற்றும் தொடர்பு விவரங்களை அனுப்ப வேண்டாம். டெலிவரிக்கு என்ன உதவி வேண்டும்?"),
    "no_promise": ("I can't promise discounts, refunds or free delivery.",
                   "छूट, रिफंड या मुफ्त डिलीवरी का वादा नहीं कर सकते।",
                   "Discount, refund ya free delivery ka promise nahi kar sakte.",
                   "தள்ளுபடி, பணம் திரும்புதல் அல்லது இலவச டெலிவரிக்கு உறுதி அளிக்க முடியாது."),
    "hold": ("I can't verify the change. Please wait for a manual check.",
             "बदलाव की पुष्टि नहीं हो सकी। कृपया टीम की जाँच का इंतज़ार करें।",
             "Change verify nahi hua. Team ke check ka wait kijiye.",
             "மாற்றத்தை உறுதிசெய்ய முடியவில்லை. குழு சரிபார்க்கும் வரை காத்திருக்கவும்."),
    "busy": ("The delivery system is busy, so nothing is scheduled yet. Please send YES again in a minute.",
             "डिलीवरी सिस्टम अभी व्यस्त है, अभी कुछ बुक नहीं हुआ। एक मिनट बाद फिर से हाँ भेजें।",
             "System abhi busy hai, abhi kuch book nahi hua. Ek minute baad phir se haan bhejiye.",
             "டெலிவரி அமைப்பு இப்போது பிஸியாக உள்ளது, இன்னும் எதுவும் பதிவு செய்யப்படவில்லை. ஒரு நிமிடம் கழித்து மீண்டும் ஆம் என்று அனுப்புங்கள்."),
    "stopped": ("Done. You won't get any more messages about this delivery.",
                "ठीक है, इस डिलीवरी के बारे में अब आपको कोई संदेश नहीं भेजा जाएगा।",
                "Theek hai, is delivery ke baare mein ab aapko koi message nahi aayega.",
                "சரி, இந்த டெலிவரி பற்றி இனி உங்களுக்கு எந்தச் செய்தியும் அனுப்பப்படாது."),
    "greet_friendly": ("Hi from {brand}!", "{brand} की ओर से नमस्ते!", "{brand} ki taraf se namaste!",
                       "{brand} சார்பாக வணக்கம்!"),
    "greet_formal": ("{brand} delivery support.", "{brand} डिलीवरी सहायता।", "{brand} delivery support.",
                     "{brand} டெலிவரி உதவி."),
    "not_allowed": ("I can't arrange that in this chat. I've passed your request to the delivery desk.",
                    "यह इस चैट में नहीं हो सकता। आपका अनुरोध डिलीवरी टीम को भेज दिया गया है।",
                    "Yeh is chat mein nahi ho sakta. Aapki request delivery team ko bhej di hai.",
                    "இதை இந்த உரையாடலில் செய்ய முடியாது. உங்கள் கோரிக்கை டெலிவரி குழுவுக்கு அனுப்பப்பட்டது."),
    "reminder": ("One reminder about your parcel. Can we help with delivery?",
                 "पार्सल की याद दिला रहे हैं। डिलीवरी में मदद चाहिए?",
                 "Parcel ka ek reminder. Delivery mein madad chahiye?",
                 "உங்கள் பார்சல் பற்றிய நினைவூட்டல். டெலிவரிக்கு உதவி வேண்டுமா?"),
    "thanks": ("Thanks for letting us know.", "बताने के लिए धन्यवाद।",
               "Batane ke liye shukriya.", "தெரிவித்ததற்கு நன்றி."),
    # Phone call (bonus). Spoken, so no "reply" or "send" wording.
    "press": ("Press {n} for {option}.", "{option} के लिए {n} दबाएँ।", "{option} ke liye {n} dabaiye.",
              "{option} க்கு {n} அழுத்தவும்."),
    "press_stop": ("Press 0 to stop all messages about this delivery.",
                   "इस डिलीवरी के संदेश बंद करने के लिए 0 दबाएँ।",
                   "Is delivery ke messages band karne ke liye 0 dabaiye.",
                   "இந்த டெலிவரி பற்றிய செய்திகளை நிறுத்த 0 அழுத்தவும்."),
    "call_bye": ("Thank you. Goodbye.", "धन्यवाद। नमस्ते।", "Shukriya. Namaste.", "நன்றி. வணக்கம்."),
    "morning": ("morning", "सुबह", "subah", "காலை"),
    "afternoon": ("afternoon", "दोपहर", "dopahar", "மதியம்"),
    "evening": ("evening", "शाम", "shaam", "மாலை"),
}


def say(language, name, **fields):
    return TEXT[name][LANGS.index(language)].format(**fields)


def opening(reason, language):
    parts = [reason]
    if reason in {"CUSTOMER_NOT_REACHABLE", "FUTURE_DELIVERY_REQUESTED"}:
        parts.append("slot")
    if reason == "ADDRESS_ISSUE":
        parts.append("address")
    return " ".join(say(language, key) for key in parts)
