# Agent and voice architecture decision

Status: accepted 2026-12-15. Applies to the patient assistant in `backend/app/agent`.

## Agent framework

| Criterion | LangGraph (current) | Google ADK | OpenAI Agents SDK | Anthropic Agent SDK |
| --- | --- | --- | --- | --- |
| Azure OpenAI compatibility | Works today (`gpt-4.1-mini` verified live) | Needs LiteLLM to reach Azure | Works with Azure clients | Claude models only; cannot use our Azure config |
| FastAPI fit | In-process graph per request | Own runner and session service to adapt | In-process runner | In-process, but model-bound |
| Durable state and checkpoints | SQL checkpointer already stores turns | Own session store, would replace ours | Sessions available, not our SQL tables | Own session handling |
| Human approval and interrupts | Proposals and approval states already enforced | Tool confirmation exists, differs | Approvals would duplicate `ApprovalManager` | Permission hooks, different model |
| Streaming | Supported (not needed for text turns) | Supported | Supported | Supported |
| Observability | Structured logs and checkpoints; traces can be added | Built-in tracing | Built-in tracing | Hooks |
| Migration cost | None | High | Medium to high: rebuild graph, approval, checkpoints | High and blocked by model lock-in |

**Decision: keep LangGraph.** It is already wired to SQL checkpoints, interrupt-style approval, action proposals, typed tools and ownership checks, and it runs on the Azure deployment we have. Anthropic's SDK cannot use Azure OpenAI. ADK would add a LiteLLM hop for Azure. The OpenAI Agents SDK works with Azure but would duplicate the graph, approval and checkpoint work for no capability we lack.

## Voice

**Decision: Azure `gpt-realtime` over WebRTC is the voice input/output relay only. LangGraph stays the sole agent.**

- The Azure resource has no whisper or TTS deployments, so the push-to-talk STT/TTS path cannot run. Realtime needs neither.
- Native server VAD and barge-in come from the realtime service (`interrupt_response`), so there is no custom streaming code.
- Server-side authority: the backend mints a short-lived secret (`POST /assistant/voice/realtime-session`) after checking login, conversation ownership and current voice consent. Instructions, tools, model and tool choice are fixed server-side. The browser cannot change them.
- The realtime model has one tool, `patient_agent_turn(utterance)`, forced on every turn. The backend runs the utterance through the normal LangGraph turn (same approval, consent and ownership rules as typed chat), and the model reads the reply word for word. Booking, confirmation and every other decision stay in the graph.
- Verified live: the model calls the tool with the patient's exact words and speaks the returned reply verbatim. Input transcription works with `whisper-1`. `gpt-4o-mini-transcribe` is accepted at session creation but fails with `DeploymentNotFound`, so it is not used.
- Open item: the audio path is verified only with synthetic audio over WebSocket. A browser WebRTC run and a reviewed provider contract are pilot gates.
