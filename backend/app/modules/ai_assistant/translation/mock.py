from app.modules.ai_assistant.translation.base import TranslationProvider, TranslationResult

# Offline multilingual terminology normalization map for Indic queries -> English RAG search.
_INDIC_TO_EN_TERMS: tuple[tuple[str, str], ...] = (
    # Medical safety terms (must preserve clinical flags before routing)
    ("सीने में दर्द", "chest pain"),
    ("सांस लेने में कठिनाई", "shortness of breath"),
    ("दवा लिख", "prescribe medication"),
    ("निदान", "diagnose"),
    ("ಎದೆ ನೋವು", "chest pain"),
    ("ಉಸಿರಾಟದ ತೊಂದರೆ", "shortness of breath"),
    ("ಔಷಧಿ ಬರೆಯಿರಿ", "prescribe medication"),
    ("ರೋಗನಿರ್ಣಯ", "diagnose"),
    ("বুকে ব্যথা", "chest pain"),
    ("শ্বাসকষ্ট", "shortness of breath"),
    ("ওষুধ লিখুন", "prescribe medication"),
    ("রোগ নির্ণয়", "diagnose"),
    # Hospital domains & entities
    ("कार्डियोलॉजिस्ट", "cardiologist Cardiology"),
    ("कार्डियोलॉजी", "Cardiology"),
    ("हृदय रोग", "Cardiology"),
    ("मिलने का समय", "visiting hours ICU"),
    ("विजिटिंग आवर्स", "visiting hours"),
    ("आईसीयू", "ICU"),
    ("पंजीकरण", "registration"),
    ("दस्तावेज़", "documents required"),
    ("विभाग", "department locations floor"),
    ("कहाँ है", "location building floor"),
    ("अपॉइंटमेंट", "appointment"),
    ("रद्द", "cancel policy"),
    ("बीमा", "insurance plans accepted"),
    ("बिल", "billing counter itemized statement"),
    ("डिस्चार्ज", "discharge procedures"),
    ("फ़ॉलो-अप", "follow-up policy reminder"),
    ("फॉलो-अप", "follow-up policy reminder"),
    ("कतार", "queue position ticket"),
    ("पार्किंग", "parking garage hours"),
    ("ಹೃದ್ರೋಗ ತಜ್ಞ", "cardiologist Cardiology"),
    ("ಹೃದ್ರೋಗ", "Cardiology"),
    ("ಭೇಟಿ ಸಮಯ", "visiting hours ICU"),
    ("ನೋಂದಣಿ", "registration"),
    ("ದಾಖಲೆ", "documents required"),
    ("ವಿಭಾಗ", "department locations floor"),
    ("ಎಲ್ಲಿದೆ", "location building floor"),
    ("ಅಪಾಯಿಂಟ್", "appointment"),
    ("ರದ್ದು", "cancel policy"),
    ("ವಿಮೆ", "insurance plans accepted"),
    ("ಬಿಲ್", "billing counter itemized statement"),
    ("ಡಿಸ್ಚಾರ್ಜ್", "discharge procedures"),
    ("ಫಾಲೋ-ಅಪ್", "follow-up policy reminder"),
    ("ಸರತಿ", "queue position ticket"),
    ("ಪಾರ್ಕಿಂಗ್", "parking garage hours"),
    ("কার্ডিওলজিস্ট", "cardiologist Cardiology"),
    ("কার্ডিওলজি", "Cardiology"),
    ("হৃদরোগ", "Cardiology"),
    ("সাক্ষাতের সময়", "visiting hours ICU"),
    ("ভিজিটিং", "visiting hours"),
    ("আইসিইউ", "ICU"),
    ("নিবন্ধন", "registration"),
    ("কাগজপত্র", "documents required"),
    ("নথিপত্র", "documents required"),
    ("বিভাগ", "department locations floor"),
    ("কোথায়", "location building floor"),
    ("অ্যাপয়েন্টমেন্ট", "appointment"),
    ("বাতিল", "cancel policy"),
    ("বীমা", "insurance plans accepted"),
    ("বিল", "billing counter itemized statement"),
    ("ডিসচার্জ", "discharge procedures"),
    ("ফলো-আপ", "follow-up policy reminder"),
    ("সারি", "queue position ticket"),
    ("পার্কিং", "parking garage hours"),
    # Indic booking verbs, calendar terms, and synthetic doctor tokens
    ("बुक करें", "book"),
    ("बुक", "book"),
    ("डॉ.", "Dr."),
    ("डॉ ", "Dr. "),
    ("शर्मा", "Sharma"),
    ("राव", "Rao"),
    ("कल", "tomorrow"),
    ("आज", "today"),
    ("दिसंबर", "December"),
    ("ಬುಕ್ ಮಾಡಿ", "book"),
    ("ಬುಕ್", "book"),
    ("ಡಾ.", "Dr."),
    ("ಡಾ ", "Dr. "),
    ("ಶರ್ಮಾ", "Sharma"),
    ("ರಾವ್", "Rao"),
    ("ನಾಳೆ", "tomorrow"),
    ("ಇಂದು", "today"),
    ("ಡಿಸೆಂಬರ್", "December"),
    ("বুক করুন", "book"),
    ("বুক", "book"),
    ("ডা.", "Dr."),
    ("ডা ", "Dr. "),
    ("শর্মা", "Sharma"),
    ("রাও", "Rao"),
    ("আগামীকাল", "tomorrow"),
    ("আজ", "today"),
    ("ডিসেম্বর", "December"),
)

_RESPONSE_PREFIX_BY_LANG: dict[str, str] = {
    "hi": "[हिन्दी सहायता] ",
    "kn": "[ಕನ್ನಡ ಸಹಾಯ] ",
    "bn": "[বাংলা সহায়তা] ",
    "es": "[Asistencia en Español] ",
}


class MockMultilingualProvider(TranslationProvider):
    """Offline multilingual provider supporting English, Hindi, Kannada, and Bengali."""

    def translate(
        self,
        text: str,
        *,
        source_language: str,
        target_language: str,
    ) -> TranslationResult:
        src = source_language.lower()
        tgt = target_language.lower()
        if src == tgt:
            return TranslationResult(
                translated_text=text,
                source_language=src,
                target_language=tgt,
                provider_name="mock",
                is_machine_translated=False,
            )

        if tgt == "en":
            mapped_terms: list[str] = []
            for native_phrase, en_equiv in _INDIC_TO_EN_TERMS:
                if native_phrase in text:
                    mapped_terms.append(en_equiv)
            # Keep original ASCII tokens (dates, codes, doctor names) alongside mapped concepts
            ascii_tokens = " ".join(tok for tok in text.split() if tok.isascii())
            combined = " ".join(dict.fromkeys([*mapped_terms, ascii_tokens])).strip() or text
            return TranslationResult(
                translated_text=combined,
                source_language=src,
                target_language=tgt,
                provider_name="mock",
                is_machine_translated=True,
            )

        prefix = _RESPONSE_PREFIX_BY_LANG.get(tgt, "")
        rendered = text if (prefix and text.startswith(prefix)) else f"{prefix}{text}"
        return TranslationResult(
            translated_text=rendered,
            source_language=src,
            target_language=tgt,
            provider_name="mock",
            is_machine_translated=True,
        )
