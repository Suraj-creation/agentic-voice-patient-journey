import pytest

from app.agent.policies import ToolPermissionPolicy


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
