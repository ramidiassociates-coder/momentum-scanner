"""Telugu / Hindi labels for the main parts of the app (tab names, hero, sign-in, key headings).

Numbers, stock names and detailed tables stay in English. Anything not listed here shows in English.
"""

LANGS = {"en": "English", "te": "తెలుగు", "hi": "हिंदी"}

_T = {
    # tab names (phone and PC)
    "📊 Market": {"te": "📊 మార్కెట్", "hi": "📊 बाज़ार"},
    "🕒 Today": {"te": "🕒 ఈరోజు", "hi": "🕒 आज"},
    "🕒 Today's market": {"te": "🕒 ఈరోజు మార్కెట్", "hi": "🕒 आज का बाज़ार"},
    "🕒 Today's market: what is moving and why": {"te": "🕒 ఈరోజు మార్కెట్: ఏవి కదులుతున్నాయి, ఎందుకు",
                                                  "hi": "🕒 आज का बाज़ार: क्या चल रहा है और क्यों"},
    "🚀 Picks": {"te": "🚀 ఎంపికలు", "hi": "🚀 चुनिंदा"},
    "🚀 Momentum picks": {"te": "🚀 మొమెంటమ్ ఎంపికలు", "hi": "🚀 मोमेंटम चुनिंदा"},
    "🔁 Swing": {"te": "🔁 స్వింగ్", "hi": "🔁 स्विंग"},
    "🔁 Swing trades": {"te": "🔁 స్వింగ్ ట్రేడ్లు", "hi": "🔁 स्विंग ट्रेड"},
    "📰 News": {"te": "📰 వార్తలు", "hi": "📰 खबरें"},
    "📰 Company news": {"te": "📰 కంపెనీ వార్తలు", "hi": "📰 कंपनी की खबरें"},
    "🌍 Economy": {"te": "🌍 ఆర్థిక వార్తలు", "hi": "🌍 अर्थव्यवस्था"},
    "🌍 Market news": {"te": "🌍 మార్కెట్ వార్తలు", "hi": "🌍 बाज़ार की खबरें"},
    "🌍 Market news: what is happening and what it means": {
        "te": "🌍 మార్కెట్ వార్తలు: ఏం జరుగుతోంది, దాని అర్థం ఏమిటి",
        "hi": "🌍 बाज़ार की खबरें: क्या हो रहा है और इसका क्या मतलब है"},
    "🌳 Long-term": {"te": "🌳 దీర్ఘకాలిక", "hi": "🌳 लंबी अवधि"},
    "🌳 Long-term ideas": {"te": "🌳 దీర్ఘకాలిక పెట్టుబడి ఆలోచనలు", "hi": "🌳 लंबी अवधि के निवेश विचार"},
    "🌳 Long-term ideas: quality companies at a fair price": {
        "te": "🌳 దీర్ఘకాలిక ఆలోచనలు: సరైన ధరలో నాణ్యమైన కంపెనీలు",
        "hi": "🌳 लंबी अवधि के विचार: सही दाम पर अच्छी कंपनियां"},
    "🔍 Search": {"te": "🔍 వెతకండి", "hi": "🔍 खोजें"},
    "🔍 Stock search": {"te": "🔍 షేర్ వెతకండి", "hi": "🔍 शेयर खोजें"},
    "📐 Technical": {"te": "📐 టెక్నికల్", "hi": "📐 तकनीकी"},
    "📐 Technical analysis": {"te": "📐 టెక్నికల్ విశ్లేషణ", "hi": "📐 तकनीकी विश्लेषण"},
    "⚡ F&O": {"te": "⚡ F&O", "hi": "⚡ F&O"},
    "⚡ Derivatives": {"te": "⚡ డెరివేటివ్స్", "hi": "⚡ डेरिवेटिव्स"},
    "🪙 Commodities": {"te": "🪙 కమోడిటీలు", "hi": "🪙 कमोडिटी"},
    "💰 Funds": {"te": "💰 ఫండ్లు", "hi": "💰 फंड"},
    "💰 Mutual funds": {"te": "💰 మ్యూచువల్ ఫండ్లు", "hi": "💰 म्यूचुअल फंड"},
    "🆕 IPOs": {"te": "🆕 IPOలు", "hi": "🆕 IPO"},
    "🆕 IPOs & GMP": {"te": "🆕 IPOలు & GMP", "hi": "🆕 IPO और GMP"},
    "🆕 IPOs: open now, coming up and just listed": {"te": "🆕 IPOలు: ఇప్పుడు తెరిచినవి, రాబోయేవి, కొత్తగా లిస్ట్ అయినవి",
                                                      "hi": "🆕 IPO: अभी खुले, आने वाले और हाल में लिस्ट हुए"},
    "🔴 Live": {"te": "🔴 లైవ్", "hi": "🔴 लाइव"},
    "🔴 Live tracker": {"te": "🔴 లైవ్ ట్రాకర్", "hi": "🔴 लाइव ट्रैकर"},
    "🏆 Track record": {"te": "🏆 ట్రాక్ రికార్డ్", "hi": "🏆 ट्रैक रिकॉर्ड"},
    "📘 Guide": {"te": "📘 గైడ్", "hi": "📘 गाइड"},
    "📘 How it works": {"te": "📘 ఇది ఎలా పనిచేస్తుంది", "hi": "📘 यह कैसे काम करता है"},
    "🎯 Paper": {"te": "🎯 పేపర్", "hi": "🎯 पेपर"},
    "🎯 Paper trading": {"te": "🎯 పేపర్ ట్రేడింగ్", "hi": "🎯 पेपर ट्रेडिंग"},
    "🧮 Tools": {"te": "🧮 టూల్స్", "hi": "🧮 टूल्स"},
    "🧮 Tax & money tools": {"te": "🧮 పన్ను & డబ్బు టూల్స్", "hi": "🧮 टैक्स और पैसे के टूल"},
    "🎓 Learn": {"te": "🎓 నేర్చుకోండి", "hi": "🎓 सीखें"},
    "🎓 Learn corner": {"te": "🎓 నేర్చుకునే మూల", "hi": "🎓 सीखने का कोना"},
    "👤 About": {"te": "👤 పరిచయం", "hi": "👤 परिचय"},
    # hero
    "NSE momentum, swing setups, funds and derivatives": {
        "te": "NSE మొమెంటమ్, స్వింగ్ సెటప్‌లు, ఫండ్లు, డెరివేటివ్స్",
        "hi": "NSE मोमेंटम, स्विंग सेटअप, फंड और डेरिवेटिव्स"},
    "Made for Ruhi & Jai Veer": {"te": "రుహి & జై వీర్ కోసం", "hi": "रूही और जय वीर के लिए"},
    # sign-in
    "👋 Welcome to Aasha Signals": {"te": "👋 ఆశా సిగ్నల్స్‌కు స్వాగతం", "hi": "👋 आशा सिग्नल्स में आपका स्वागत है"},
    "Free for everyone. Tell us who you are once and this device remembers you.": {
        "te": "అందరికీ ఉచితం. ఒక్కసారి మీ వివరాలు ఇవ్వండి, ఈ ఫోన్/కంప్యూటర్ మిమ్మల్ని గుర్తుంచుకుంటుంది.",
        "hi": "सबके लिए मुफ़्त। एक बार अपनी जानकारी दें, यह डिवाइस आपको याद रखेगा।"},
    "Your name": {"te": "మీ పేరు", "hi": "आपका नाम"},
    "E-mail (required)": {"te": "ఈ-మెయిల్ (తప్పనిసరి)", "hi": "ई-मेल (ज़रूरी)"},
    "Mobile / WhatsApp number (optional)": {"te": "మొబైల్ / వాట్సాప్ నంబర్ (ఐచ్ఛికం)",
                                            "hi": "मोबाइल / व्हाट्सऐप नंबर (वैकल्पिक)"},
    "Also e-mail me the short daily market update (unsubscribe any time)": {
        "te": "రోజువారీ చిన్న మార్కెట్ అప్‌డేట్ నాకు ఈ-మెయిల్ చేయండి (ఎప్పుడైనా ఆపవచ్చు)",
        "hi": "मुझे रोज़ का छोटा मार्केट अपडेट ई-मेल करें (कभी भी बंद कर सकते हैं)"},
    "Start using Aasha Signals": {"te": "ఆశా సిగ్నల్స్ ప్రారంభించండి", "hi": "आशा सिग्नल्स शुरू करें"},
    # key headings
    "Sector strength (sorted by 3-month return)": {"te": "రంగాల బలం (3 నెలల రాబడి ప్రకారం)",
                                                   "hi": "सेक्टर की मज़बूती (3 महीने के रिटर्न के अनुसार)"},
    "Today's swing setups (all NSE stocks)": {"te": "ఈ రోజు స్వింగ్ సెటప్‌లు (అన్ని NSE షేర్లు)",
                                              "hi": "आज के स्विंग सेटअप (सभी NSE शेयर)"},
    "Technical analysis, explained simply": {"te": "టెక్నికల్ విశ్లేషణ, సులభంగా", "hi": "तकनीकी विश्लेषण, आसान भाषा में"},
    "How Aasha Signals picks stocks": {"te": "ఆశా సిగ్నల్స్ షేర్లను ఎలా ఎంచుకుంటుంది",
                                       "hi": "आशा सिग्नल्स शेयर कैसे चुनता है"},
    "🏆 Live track record: how our signals did afterwards": {
        "te": "🏆 లైవ్ ట్రాక్ రికార్డ్: మా సిగ్నల్స్ తర్వాత ఎలా చేశాయి",
        "hi": "🏆 लाइव ट्रैक रिकॉर्ड: हमारे सिग्नल बाद में कैसे रहे"},
    "Paper trading: practise with virtual ₹10 lakh": {
        "te": "పేపర్ ట్రేడింగ్: వర్చువల్ ₹10 లక్షలతో సాధన చేయండి",
        "hi": "पेपर ट्रेडिंग: वर्चुअल ₹10 लाख से अभ्यास करें"},
    "🧮 Tax & money tools": {"te": "🧮 పన్ను & డబ్బు టూల్స్", "hi": "🧮 टैक्स और पैसे के टूल"},
    "🎓 Learn corner: 2-minute lessons": {"te": "🎓 నేర్చుకునే మూల: 2 నిమిషాల పాఠాలు",
                                          "hi": "🎓 सीखने का कोना: 2 मिनट के पाठ"},
    "Short, plain-language lessons. Each ends with one quick question to check yourself.": {
        "te": "చిన్న, సులభమైన పాఠాలు (ఇంగ్లీషులో). ప్రతి పాఠం చివర ఒక చిన్న ప్రశ్న ఉంటుంది.",
        "hi": "छोटे, आसान पाठ (अंग्रेज़ी में)। हर पाठ के अंत में एक छोटा सवाल है।"},
    "🔍 One stock": {"te": "🔍 ఒక షేర్", "hi": "🔍 एक शेयर"},
    "⚖️ Compare 2-3 stocks": {"te": "⚖️ 2-3 షేర్లు పోల్చండి", "hi": "⚖️ 2-3 शेयरों की तुलना"},
}

LANG = "en"


def set_lang(code: str) -> None:
    global LANG
    LANG = code if code in LANGS else "en"


def t(text: str) -> str:
    """Text in the chosen language, or the English text when there is no translation."""
    if LANG == "en":
        return text
    return _T.get(text, {}).get(LANG, text)
