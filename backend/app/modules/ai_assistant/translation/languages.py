SUPPORTED_LANGUAGES: tuple[str, ...] = ("en", "hi", "kn", "bn")

LANGUAGE_NAMES: dict[str, str] = {
    "en": "English",
    "hi": "Hindi",
    "kn": "Kannada",
    "bn": "Bengali",
    "es": "Spanish",
}

# Exact FLORES-200 / AI4Bharat IndicTrans2 script tags
FLORES_CODES: dict[str, str] = {
    "en": "eng_Latn",
    "hi": "hin_Deva",
    "kn": "kan_Knda",
    "bn": "ben_Beng",
}


def normalize_language_code(lang: str | None, *, fallback: str = "en") -> str:
    if not lang:
        return fallback
    code = lang.strip().lower()
    if code in LANGUAGE_NAMES:
        return code
    return fallback
