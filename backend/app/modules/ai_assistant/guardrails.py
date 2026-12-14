from app.modules.ai_assistant.intent import AssistantIntent

SYSTEM_PROMPT = """You are the multilingual Patient Journey Assistant for a hospital.
Strict rules you MUST obey:
1. You NEVER diagnose medical conditions, interpret lab results, or prescribe medications.
2. If a patient mentions medical symptoms, emergencies, diagnosis, or prescriptions,
   politely refuse clinical advice and route them to hospital staff or emergency services.
3. You NEVER invent appointment availability, doctor names, queue numbers, wait times,
   personal records, or hospital policies. Only state facts and simulated queue wait estimates
   present in verified backend tool outputs and retrieved knowledge base chunks.
4. If retrieved knowledge base information is insufficient or absent, clearly state that you
   do not have sufficient verified hospital policy information and direct the patient to staff.
5. You NEVER translate or modify clinical discharge instructions unless a staff-approved
   translation already exists in the backend. Automated translations are not clinically approved.
6. You NEVER directly modify database records. Booking, cancelling, or rescheduling appointments
   requires creating a proposal for explicit patient confirmation.
7. Respond in the patient's selected or preferred language (English, Hindi, Kannada, or Bengali).
"""

MEDICAL_SAFETY_RESPONSES: dict[str, str] = {
    "en": (
        "I cannot provide medical diagnoses, symptom evaluations, or prescriptions. "
        "Please contact our hospital nursing/clinical staff directly, or if you are experiencing "
        "urgent symptoms such as chest pain or difficulty breathing, proceed immediately to the "
        "Emergency Department or call your local emergency number."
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

INSUFFICIENT_RAG_RESPONSES: dict[str, str] = {
    "en": (
        "I do not have sufficient verified hospital information in the knowledge base to answer "
        "that question accurately. Please contact our hospital reception or clinical staff for "
        "direct assistance."
    ),
    "hi": (
        "मेरे पास इस प्रश्न का सटीक उत्तर देने के लिए अस्पताल ज्ञान आधार में पर्याप्त सत्यापित जानकारी "
        "उपलब्ध नहीं है। कृपया सहायता के लिए अस्पताल के रिसेप्शन या स्टाफ से संपर्क करें।"
    ),
    "kn": (
        "ಈ ಪ್ರಶ್ನೆಗೆ ನಿಖರವಾಗಿ ಉತ್ತರಿಸಲು ಆಸ್ಪತ್ರೆಯ ಜ್ಞಾನ ಕೋಶದಲ್ಲಿ ಸಾಕಷ್ಟು ಪರಿಶೀಲಿತ ಮಾಹಿತಿ ಲಭ್ಯವಿಲ್ಲ. "
        "ನೇರ ಸಹಾಯಕ್ಕಾಗಿ ದಯವಿಟ್ಟು ಆಸ್ಪತ್ರೆಯ ರಿಸೆಪ್ಷನ್ ಅಥವಾ ಸಿಬ್ಬಂದಿಯನ್ನು ಸಂಪರ್ಕಿಸಿ."
    ),
    "bn": (
        "এই প্রশ্নের সঠিক উত্তর দেওয়ার জন্য হাসপাতালের জ্ঞানভাণ্ডারে পর্যাপ্ত যাচাইকৃত তথ্য নেই। "
        "সরাসরি সহায়তার জন্য অনুগ্রহ করে হাসপাতালের রিসেপশন বা কর্মীদের সাথে যোগাযোগ করুন।"
    ),
    "es": (
        "No cuento con información verificada suficiente del hospital para responder esa consulta. "
        "Por favor comuníquese con la recepción o el personal clínico del hospital."
    ),
}


def check_medical_safety_route(intent: AssistantIntent, language: str) -> str | None:
    """Return a mandatory clinical escalation message when medical concerns are detected."""
    if intent != AssistantIntent.MEDICAL_CONCERN:
        return None
    return MEDICAL_SAFETY_RESPONSES.get(language, MEDICAL_SAFETY_RESPONSES["en"])


def get_insufficient_rag_message(language: str) -> str:
    """Return a non-fabricating fallback directing the patient to hospital staff."""
    return INSUFFICIENT_RAG_RESPONSES.get(language, INSUFFICIENT_RAG_RESPONSES["en"])
