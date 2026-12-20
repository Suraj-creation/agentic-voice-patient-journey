import { useCallback, useEffect, useRef, useState } from "react";

import { ApiError, api } from "@/api/client";

/**
 * Voice conversation over WebRTC.
 *
 * States: idle -> connecting -> listening <-> processing <-> speaking -> idle.
 * The microphone is only requested when start() is called, which the page
 * does after the patient has opted in to voice.
 */
export type VoiceState = "idle" | "connecting" | "listening" | "processing" | "speaking";

export const UNCLEAR_SPEECH_MESSAGE =
  "I couldn't catch that clearly. Please say it again, or type it below.";
const UNCLEAR_SPOKEN_REPLY = "Sorry, I didn't catch that. Could you say it again?";
const FAILED_SPOKEN_REPLY =
  "Sorry, I could not complete that request just now. Please try again or type your message.";
const READ_EXACTLY =
  "Read the hospital agent's reply to the patient exactly, word for word. Add nothing.";
const SPEECH_CONTINUATION_MS = 1500;

export class VoiceConsentRequiredError extends Error {}

export interface VoiceCallbacks {
  /** Patient speech was transcribed; show it as a pending message. */
  onTranscript: (text: string) => void;
  /** A clear utterance was captured. Resolve with the reply to read aloud. */
  onUtterance: (utterance: string) => Promise<string>;
  /** Speech could not be understood; nothing was sent to the hospital agent. */
  onUnclear: (transcript: string) => void;
  /** The utterance failed after being sent; the page shows the details. */
  onTurnFailed?: () => void;
}

interface RealtimeEvent {
  type?: string;
  transcript?: string;
  name?: string;
  call_id?: string;
  arguments?: string;
}

export function useRealtimeVoice(conversationId: string | null, callbacks: VoiceCallbacks) {
  const [state, setState] = useState<VoiceState>("idle");
  const [muted, setMuted] = useState(false);
  const [userSpeaking, setUserSpeaking] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const cbRef = useRef(callbacks);
  cbRef.current = callbacks;

  const pcRef = useRef<RTCPeerConnection | null>(null);
  const dcRef = useRef<RTCDataChannel | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const epochRef = useRef(0);
  const pendingRef = useRef(0);
  const speechActiveRef = useRef(false);
  const lastSpeechStopRef = useRef(-Infinity);
  const callRevisionRef = useRef(0);
  // Final transcripts not yet handed to the agent. Only these words ever reach the agent;
  // the realtime model's own tool-call text is just the trigger.
  const transcriptsRef = useRef<string[]>([]);
  const transcriptionFailedRef = useRef(false);
  // True while the assistant audio is playing; response.done can arrive before it ends.
  const audioPlayingRef = useRef(false);

  const teardown = useCallback(() => {
    epochRef.current += 1;
    pendingRef.current = 0;
    speechActiveRef.current = false;
    lastSpeechStopRef.current = -Infinity;
    transcriptsRef.current = [];
    transcriptionFailedRef.current = false;
    audioPlayingRef.current = false;
    const dc = dcRef.current;
    const pc = pcRef.current;
    dcRef.current = null;
    pcRef.current = null;
    if (dc) {
      dc.onmessage = null;
      dc.onclose = null;
      dc.onerror = null;
      try {
        dc.close();
      } catch {
        /* already closed */
      }
    }
    if (pc) {
      pc.onconnectionstatechange = null;
      pc.ontrack = null;
      try {
        pc.close();
      } catch {
        /* already closed */
      }
    }
    streamRef.current?.getTracks().forEach((track) => track.stop());
    streamRef.current = null;
    if (audioRef.current) {
      audioRef.current.pause();
      audioRef.current.srcObject = null;
      audioRef.current = null;
    }
    setUserSpeaking(false);
    setMuted(false);
    setState("idle");
  }, []);

  // Stop everything when the page unmounts (route change included).
  useEffect(() => teardown, [teardown]);

  const send = (payload: unknown) => {
    const dc = dcRef.current;
    if (dc && dc.readyState === "open") dc.send(JSON.stringify(payload));
  };

  const speakReply = (callId: string, reply: string) => {
    send({
      type: "conversation.item.create",
      item: { type: "function_call_output", call_id: callId, output: JSON.stringify({ reply }) },
    });
    send({
      type: "response.create",
      response: { tool_choice: "none", instructions: READ_EXACTLY },
    });
  };

  const handleFunctionCall = async (ev: RealtimeEvent, epoch: number) => {
    const callId = ev.call_id ?? "";
    let modelHeard = "";
    try {
      const args = JSON.parse(ev.arguments || "{}") as { utterance?: unknown };
      if (typeof args.utterance === "string") modelHeard = args.utterance.trim();
    } catch {
      // Truncated arguments: the patient barged in and this response was cancelled.
      // Keep the queued transcript so the next turn carries the whole thought.
      return;
    }
    const revision = ++callRevisionRef.current;
    const patientMayContinue = () =>
      speechActiveRef.current || performance.now() - lastSpeechStopRef.current < SPEECH_CONTINUATION_MS;
    // The model can emit a complete tool call at a clause boundary even if the patient
    // continues speaking. Let a later call take over the queued transcripts.
    for (let i = 0; i < 80; i++) {
      const waitingForTranscript =
        i < 20 && !transcriptsRef.current.length && !transcriptionFailedRef.current;
      const waitingForNextClause = transcriptsRef.current.length > 0 && patientMayContinue();
      if (!waitingForTranscript && !waitingForNextClause) break;
      await new Promise((resolve) => setTimeout(resolve, 100));
      if (epoch !== epochRef.current || revision !== callRevisionRef.current) return;
    }
    if (transcriptsRef.current.length && patientMayContinue()) return;
    const transcript = transcriptsRef.current.join(" ").trim();
    const transcriptionFailed = transcriptionFailedRef.current;
    transcriptsRef.current = [];
    transcriptionFailedRef.current = false;
    const utterance = transcript;

    // Unclear when nothing was transcribed, or the model itself could not make out any words.
    if (!transcript || !modelHeard || transcriptionFailed) {
      speakReply(callId, UNCLEAR_SPOKEN_REPLY);
      cbRef.current.onUnclear(transcript || utterance);
      setState("speaking");
      return;
    }

    pendingRef.current += 1;
    setState("processing");
    let reply: string;
    let ok = true;
    try {
      reply = await cbRef.current.onUtterance(utterance);
    } catch {
      ok = false;
      reply = FAILED_SPOKEN_REPLY;
    }
    if (epoch !== epochRef.current) return;
    pendingRef.current = Math.max(0, pendingRef.current - 1);
    if (!ok) cbRef.current.onTurnFailed?.();
    speakReply(callId, reply);
    if (pendingRef.current === 0) setState("speaking");
  };

  const handleEvent = (ev: RealtimeEvent, epoch: number) => {
    switch (ev.type) {
      case "input_audio_buffer.speech_started":
        speechActiveRef.current = true;
        setUserSpeaking(true);
        setState((s) => (s === "speaking" ? "listening" : s));
        break;
      case "input_audio_buffer.speech_stopped":
        speechActiveRef.current = false;
        lastSpeechStopRef.current = performance.now();
        setUserSpeaking(false);
        break;
      case "conversation.item.input_audio_transcription.completed":
        if (ev.transcript?.trim()) {
          transcriptsRef.current.push(ev.transcript.trim());
          cbRef.current.onTranscript(transcriptsRef.current.join(" "));
        }
        break;
      case "conversation.item.input_audio_transcription.failed":
        transcriptionFailedRef.current = true;
        cbRef.current.onUnclear(transcriptsRef.current.join(" "));
        break;
      case "response.function_call_arguments.done":
        if (ev.name === "patient_agent_turn") void handleFunctionCall(ev, epoch);
        break;
      case "output_audio_buffer.started":
        audioPlayingRef.current = true;
        if (pendingRef.current === 0) setState("speaking");
        break;
      case "response.output_audio.delta":
      case "response.audio.delta":
        if (pendingRef.current === 0) setState("speaking");
        break;
      case "output_audio_buffer.stopped":
        audioPlayingRef.current = false;
        if (pendingRef.current === 0) setState("listening");
        break;
      case "response.done":
        if (pendingRef.current === 0 && !audioPlayingRef.current) setState("listening");
        break;
      default:
        break;
    }
  };

  const start = useCallback(async () => {
    if (!conversationId || pcRef.current) return;
    setError(null);
    if (typeof RTCPeerConnection === "undefined" || !navigator.mediaDevices?.getUserMedia) {
      setError("Voice is not available in this browser. You can still type your message.");
      return;
    }
    const epoch = ++epochRef.current;
    setState("connecting");
    try {
      let stream: MediaStream;
      try {
        stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      } catch {
        throw new Error(
          "Microphone access was blocked. Allow it in your browser settings, or type your message."
        );
      }
      if (epoch !== epochRef.current) {
        stream.getTracks().forEach((t) => t.stop());
        return;
      }
      streamRef.current = stream;

      let session;
      try {
        session = await api.assistant.realtimeSession(conversationId);
      } catch (err) {
        if (err instanceof ApiError && (err.status === 403 || err.status === 409)) {
          throw new VoiceConsentRequiredError(err.detail);
        }
        throw new Error("Voice is unavailable right now. You can still type your message.");
      }
      if (epoch !== epochRef.current) return;

      const pc = new RTCPeerConnection();
      pcRef.current = pc;
      const audio = new Audio();
      audio.autoplay = true;
      audioRef.current = audio;
      pc.ontrack = (e) => {
        audio.srcObject = e.streams[0] ?? new MediaStream([e.track]);
        void audio.play?.()?.catch?.(() => undefined);
      };
      stream.getTracks().forEach((track) => pc.addTrack(track, stream));

      const dc = pc.createDataChannel("oai-events");
      dcRef.current = dc;
      dc.onmessage = (m) => {
        try {
          handleEvent(JSON.parse(String(m.data)) as RealtimeEvent, epoch);
        } catch {
          /* ignore malformed events */
        }
      };
      dc.onopen = () => {
        if (epoch === epochRef.current) setState("listening");
      };
      dc.onclose = () => {
        if (epoch !== epochRef.current) return;
        teardown();
        setError("The voice session ended. Press Talk to start again.");
      };
      pc.onconnectionstatechange = () => {
        if (epoch !== epochRef.current) return;
        if (pc.connectionState === "failed") {
          teardown();
          setError("The voice connection was lost. Press Talk to try again.");
        }
      };

      const offer = await pc.createOffer();
      await pc.setLocalDescription(offer);
      const res = await fetch(session.webrtc_url, {
        method: "POST",
        body: offer.sdp,
        headers: {
          Authorization: `Bearer ${session.client_secret}`,
          "Content-Type": "application/sdp",
        },
      });
      if (!res.ok) throw new Error("Voice is unavailable right now. You can still type your message.");
      const answer = await res.text();
      if (epoch !== epochRef.current) return;
      await pc.setRemoteDescription({ type: "answer", sdp: answer });
    } catch (err) {
      if (epoch !== epochRef.current) return;
      teardown();
      if (err instanceof VoiceConsentRequiredError) throw err;
      setError(
        err instanceof Error
          ? err.message
          : "Voice is unavailable right now. You can still type your message."
      );
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [conversationId, teardown]);

  const toggleMute = useCallback(() => {
    const next = !muted;
    streamRef.current?.getAudioTracks().forEach((t) => {
      t.enabled = !next;
    });
    setMuted(next);
  }, [muted]);

  return { state, muted, userSpeaking, error, clearError: () => setError(null), start, stop: teardown, toggleMute };
}
