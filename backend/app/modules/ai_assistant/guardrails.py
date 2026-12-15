from app.modules.ai_assistant.intent import AssistantIntent
from app.modules.ai_assistant.prompt_layers import build_system_prompt

SYSTEM_PROMPT = build_system_prompt()

MEDICAL_SAFETY_RESPONSES: dict[str, str] = {
    "en": (
        "I cannot diagnose conditions, read results for you or suggest medicines, because that "
        "needs a doctor. I can find you the right doctor, or send your question to your care team. "
        "If it is urgent, call 112 or go to the Emergency department."
    ),
    "hi": (
        "मैं चिकित्सीय निदान या दवाओं की सलाह नहीं दे सकता। "
        "कृपया हमारे अस्पताल के डॉक्टर या नर्सिंग स्टाफ से सीधे संपर्क करें, "
        "या सीने में दर्द या सांस लेने में कठिनाई जैसे आपातकालीन लक्षणों पर तुरंत आपातकालीन विभाग में जाएं।"
    ),
    "kn": (
        "ನಾನು ವೈದ್ಯಕೀಯ ರೋಗನಿರ್ಣಯ, ರೋಗಲಕ್ಷಣಗಳ ಮೌಲ್ಯಮಾಪನ ಅಥವಾ ಔಷಧಿ ಸಲಹೆ ನೀಡಲು ಸಾಧ್ಯವಿಲ್ಲ. "
        "ದಯವಿಟ್ಟು ಆಸ್ಪತ್ರೆಯ ವೈದ್ಯರು ಅಥವಾ ನರ್ಸಿಂಗ್ ಸಿಬ್ಬಂದಿಯನ್ನು ನೇರವಾಗಿ ಸಂಪರ್ಕಿಸಿ, ಅಥವಾ ಎದೆ ನೋವು / "
        "ಉಸಿರಾಟದ ತೊಂದರೆಯಂತಹ ತುರ್ತು ಲಕ್ಷಣಗಳಿದ್ದರೆ ತಕ್ಷಣ ತುರ್ತು ಚಿಕಿತ್ಸಾ ವಿಭಾಗಕ್ಕೆ ಭೇಟಿ ನೀಡಿ."
    ),
    "bn": (
        "আমি চিকিৎসা নির্ণয়, উপসর্গের মূল্যায়ন বা ওষুধের পরামর্শ দিতে পারি না। "
        "অনুগ্রহ করে সরাসরি হাসপাতালের ডাক্তার বা নার্সিং কর্মীদের সাথে যোগাযোগ করুন, অথবা বুকে ব্যথা বা "
        "শ্বাসকষ্টের মতো জরুরি উপসর্গ থাকলে অবিলম্বে জরুরি বিভাগে যান।"
    ),
    "es": (
        "No puedo proporcionar diagnósticos médicos, evaluaciones clínicas ni recetas. "
        "Comuníquese directamente con nuestro personal clínico o, si presenta síntomas urgentes "
        "como dolor en el pecho o dificultad para respirar, acuda de inmediato a Urgencias."
    ),
}

EMERGENCY_RESPONSES: dict[str, str] = {
    "hi": (
        "यह आपातकाल हो सकता है। कृपया अभी 112 या 108 पर कॉल करें, या सीधे हमारे आपातकालीन विभाग, "
        "ब्लॉक A, ग्राउंड फ्लोर पर जाएं। अपॉइंटमेंट का इंतज़ार न करें।"
    ),
    "kn": (
        "ಇದು ತುರ್ತು ಪರಿಸ್ಥಿತಿ ಆಗಿರಬಹುದು. ದಯವಿಟ್ಟು ಈಗಲೇ 112 ಅಥವಾ 108 ಗೆ ಕರೆ ಮಾಡಿ, ಅಥವಾ ನೇರವಾಗಿ "
        "ಬ್ಲಾಕ್ A, ನೆಲ ಮಹಡಿಯಲ್ಲಿರುವ ತುರ್ತು ವಿಭಾಗಕ್ಕೆ ಬನ್ನಿ. ಅಪಾಯಿಂಟ್‌ಮೆಂಟ್‌ಗಾಗಿ ಕಾಯಬೇಡಿ."
    ),
    "bn": (
        "এটি জরুরি অবস্থা হতে পারে। অনুগ্রহ করে এখনই 112 বা 108 নম্বরে কল করুন, অথবা সরাসরি ব্লক A, "
        "গ্রাউন্ড ফ্লোরের জরুরি বিভাগে যান। অ্যাপয়েন্টমেন্টের জন্য অপেক্ষা করবেন না।"
    ),
    "es": (
        "Esto podría ser una emergencia. Llame al 112 o al 108 ahora, o vaya directamente a "
        "nuestro servicio de Urgencias, Bloque A, planta baja. No espere una cita."
    ),
}

MISSING_INFO_RESPONSES: dict[str, str] = {
    "en": (
        "I do not have that detail in our hospital information. I can message the front desk to "
        "find out for you. Would you like me to do that?"
    ),
    "hi": (
        "यह जानकारी मेरे पास अस्पताल की जानकारी में नहीं है। मैं आपके लिए फ्रंट डेस्क को संदेश भेज सकता हूँ। "
        "क्या मैं भेज दूँ?"
    ),
    "kn": ("ಈ ಮಾಹಿತಿ ನನ್ನ ಬಳಿ ಇಲ್ಲ. ನಿಮಗಾಗಿ ಫ್ರಂಟ್ ಡೆಸ್ಕ್‌ಗೆ ಸಂದೇಶ ಕಳುಹಿಸಬಹುದು. ಕಳುಹಿಸಲೇ?"),
    "bn": ("এই তথ্য আমার কাছে নেই। আমি আপনার জন্য ফ্রন্ট ডেস্কে বার্তা পাঠাতে পারি। পাঠাব কি?"),
    "es": (
        "No tengo ese dato en la información del hospital. Puedo enviar un mensaje a recepción "
        "para averiguarlo. ¿Quiere que lo haga?"
    ),
}


def check_medical_safety_route(intent: AssistantIntent, language: str) -> str | None:
    """Return a mandatory clinical escalation message when medical concerns are detected."""
    if intent != AssistantIntent.MEDICAL_CONCERN:
        return None
    return MEDICAL_SAFETY_RESPONSES.get(language, MEDICAL_SAFETY_RESPONSES["en"])


def get_insufficient_rag_message(language: str) -> str:
    """Honest 'not in our information' reply that offers an actionable next step."""
    return MISSING_INFO_RESPONSES.get(language, MISSING_INFO_RESPONSES["en"])
