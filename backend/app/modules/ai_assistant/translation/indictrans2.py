import logging
from typing import Any

import httpx

from app.core.exceptions import ExternalServiceError
from app.modules.ai_assistant.translation.base import TranslationProvider, TranslationResult
from app.modules.ai_assistant.translation.languages import FLORES_CODES

logger = logging.getLogger(__name__)


def to_flores_code(lang: str) -> str:
    code = FLORES_CODES.get(lang.lower())
    if code is None:
        raise ExternalServiceError(f"Language '{lang}' is not configured for IndicTrans2.")
    return code


class IndicTrans2HttpProvider(TranslationProvider):
    """Adapter calling a self-hosted AI4Bharat IndicTrans2 inference sidecar over HTTP."""

    def __init__(
        self,
        *,
        endpoint_url: str,
        model_name: str = "ai4bharat/indictrans2-en-indic-dist-200M",
        timeout_seconds: float = 15.0,
    ) -> None:
        self._endpoint_url = endpoint_url.rstrip("/")
        self._model_name = model_name
        self._timeout_seconds = timeout_seconds

    def translate(
        self,
        text: str,
        *,
        source_language: str,
        target_language: str,
    ) -> TranslationResult:
        if source_language == target_language:
            return TranslationResult(
                translated_text=text,
                source_language=source_language,
                target_language=target_language,
                provider_name="indictrans2_http",
                is_machine_translated=False,
            )

        src_flores = to_flores_code(source_language)
        tgt_flores = to_flores_code(target_language)
        try:
            with httpx.Client(timeout=self._timeout_seconds) as client:
                resp = client.post(
                    f"{self._endpoint_url}/translate",
                    json={
                        "model": self._model_name,
                        "src_lang": src_flores,
                        "tgt_lang": tgt_flores,
                        "sentences": [text],
                    },
                )
                resp.raise_for_status()
                payload: dict[str, Any] = resp.json()
        except Exception as exc:
            logger.warning("IndicTrans2 HTTP request failed: %s", type(exc).__name__)
            raise ExternalServiceError("IndicTrans2 translation service is unavailable.") from exc

        translations = payload.get("translations") or []
        if not translations or not str(translations[0]).strip():
            raise ExternalServiceError("IndicTrans2 returned an empty translation.")

        return TranslationResult(
            translated_text=str(translations[0]).strip(),
            source_language=source_language,
            target_language=target_language,
            provider_name="indictrans2_http",
            is_machine_translated=True,
        )


class IndicTrans2LocalProvider(TranslationProvider):
    """Optional in-process HuggingFace + IndicTransToolkit runner when ML deps are installed."""

    def __init__(self, *, model_name: str = "ai4bharat/indictrans2-en-indic-dist-200M") -> None:
        self._model_name = model_name

    def translate(
        self,
        text: str,
        *,
        source_language: str,
        target_language: str,
    ) -> TranslationResult:
        if source_language == target_language:
            return TranslationResult(
                translated_text=text,
                source_language=source_language,
                target_language=target_language,
                provider_name="indictrans2_local",
                is_machine_translated=False,
            )

        try:
            import torch
            from IndicTransToolkit.processor import IndicProcessor
            from transformers import AutoModelForSeq2SeqLM, AutoTokenizer
        except ImportError as exc:
            raise ExternalServiceError(
                "Local IndicTrans2 dependencies (torch, transformers, IndicTransToolkit) "
                "are not installed. Configure an IndicTrans2 HTTP sidecar or another provider."
            ) from exc

        src_flores = to_flores_code(source_language)
        tgt_flores = to_flores_code(target_language)
        device = "cuda" if torch.cuda.is_available() else "cpu"

        model_id = self._model_name
        if source_language != "en" and target_language == "en" and "en-indic" in model_id:
            model_id = model_id.replace("en-indic", "indic-en")

        tokenizer = AutoTokenizer.from_pretrained(model_id, trust_remote_code=True)
        model = AutoModelForSeq2SeqLM.from_pretrained(model_id, trust_remote_code=True).to(device)
        processor = IndicProcessor(inference=True)
        batch = processor.preprocess_batch([text], src_lang=src_flores, tgt_lang=tgt_flores)
        inputs = tokenizer(batch, padding="longest", truncation=True, return_tensors="pt").to(
            device
        )
        with torch.no_grad():
            tokens = model.generate(**inputs, num_beams=4, max_length=256)
        decoded = tokenizer.batch_decode(
            tokens, skip_special_tokens=True, clean_up_tokenization_spaces=True
        )
        post = processor.postprocess_batch(decoded, lang=tgt_flores)
        return TranslationResult(
            translated_text=post[0].strip(),
            source_language=source_language,
            target_language=target_language,
            provider_name="indictrans2_local",
            is_machine_translated=True,
        )
