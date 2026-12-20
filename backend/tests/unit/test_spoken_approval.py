import pytest

from app.agent.policies import ToolPermissionPolicy
from app.modules.ai_assistant.voice.realtime import build_realtime_session


@pytest.mark.parametrize("text", ["Yes. Book it.", "Yes! Please confirm.", "Yep. Go ahead."])
def test_transcription_sentence_breaks_can_still_confirm(text):
    assert ToolPermissionPolicy.classify_confirmation_reply(text) == "confirm"
    assert ToolPermissionPolicy.classify_confirmation_reply(text, speech_confidence=0.5) == (
        "ambiguous"
    )


@pytest.mark.parametrize("text", [
    "Yes. Book it?",
    "Yes. Book it and tell me the room.",
    "Yes, book it at 3.",
    "Yes. Confirm after I ask my doctor.",
])
def test_only_an_unconditional_spoken_confirmation_can_commit(text):
    assert ToolPermissionPolicy.classify_confirmation_reply(text) == "ambiguous"


def test_realtime_does_not_require_silent_audio_frames(test_settings):
    session = build_realtime_session(test_settings)
    turn_detection = session["audio"]["input"]["turn_detection"]
    assert turn_detection["type"] == "semantic_vad"
    assert turn_detection["eagerness"] == "low"
    assert turn_detection["create_response"] and turn_detection["interrupt_response"]
