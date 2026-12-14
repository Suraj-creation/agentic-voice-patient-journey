import {
  AlertTriangle,
  BookOpen,
  Bot,
  Check,
  Globe,
  Info,
  Loader2,
  MessageSquare,
  Mic,
  PauseCircle,
  Send,
  Sparkles,
  Square,
  Volume2,
  VolumeX,
  X,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";

import { ApiError, api } from "@/api/client";
import { ErrorAlert, LoadingState, SuccessAlert } from "@/components/common/FeedbackStates";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import type {
  AIConversationRead,
  AIMessageRead,
  AppointmentRead,
  PatientJourneyRead,
  RegistrationRead,
  VoiceSynthesizeResponse,
} from "@/types/api";

type ChatLang = "en" | "hi" | "kn" | "bn";

const SUPPORTED_CHAT_LANGS: readonly ChatLang[] = ["en", "hi", "kn", "bn"];

function toSupportedLang(code?: string | null): ChatLang {
  if (code && SUPPORTED_CHAT_LANGS.includes(code as ChatLang)) {
    return code as ChatLang;
  }
  return "en";
}

function blobToBase64(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error("Could not read recorded audio."));
    reader.onloadend = () => {
      const raw = String(reader.result || "");
      const idx = raw.indexOf(",");
      resolve(idx >= 0 ? raw.slice(idx + 1) : raw);
    };
    reader.readAsDataURL(blob);
  });
}

function getProposalConfirmLabel(actionType: string): string {
  switch (actionType) {
    case "BOOK_APPOINTMENT":
      return "Confirm Booking";
    case "RESCHEDULE_APPOINTMENT":
      return "Confirm Reschedule";
    case "CANCEL_APPOINTMENT":
      return "Confirm Cancellation";
    case "SUBMIT_REGISTRATION":
      return "Confirm Registration";
    case "CHECK_IN_VISIT":
      return "Confirm Check-In";
    case "UPDATE_PATIENT_PROFILE":
      return "Confirm Profile Update";
    default:
      return "Confirm Action";
  }
}

const TOOL_BADGE_LABELS: Record<string, string> = {
  search_doctors: "Searched doctors",
  check_available_slots: "Checked availability",
  create_pending_booking: "Prepared booking",
  confirm_appointment_booking: "Booked appointment",
  reschedule_appointment: "Rescheduled appointment",
  cancel_appointment: "Cancelled appointment",
  get_patient_appointments: "Checked appointments",
  get_patient_journey: "Checked journey",
  get_registration_status: "Checked registration",
  submit_registration: "Submitted registration",
  get_queue_position: "Checked queue",
  check_in_patient: "Checked in visit",
  retrieve_approved_discharge_instructions: "Checked discharge",
  get_followup_schedule: "Checked follow-ups",
  get_patient_notifications: "Checked notifications",
  update_patient_profile: "Updated profile",
  search_hospital_faq: "Searched hospital FAQs",
};

interface InteractiveSlotOption {
  doctor_name?: string;
  scheduled_at: string;
  is_alternative: boolean;
}

function extractInteractiveSlots(msg: AIMessageRead): InteractiveSlotOption[] {
  if (msg.sender !== "assistant" || msg.action_proposal) return [];
  const toolResults = msg.tool_results_json || [];
  const slots: InteractiveSlotOption[] = [];
  const seen = new Set<string>();

  for (const entry of toolResults) {
    const tool = typeof entry.tool === "string" ? entry.tool : "";
    const result =
      entry.result && typeof entry.result === "object"
        ? (entry.result as Record<string, unknown>)
        : null;
    if (!result) continue;

    const rawList =
      tool === "create_pending_booking" && Array.isArray(result.alternative_slots)
        ? result.alternative_slots
        : tool === "check_available_slots" && Array.isArray(result.slots)
          ? result.slots
          : null;
    if (!rawList) continue;

    for (const item of rawList) {
      if (!item || typeof item !== "object") continue;
      const rec = item as Record<string, unknown>;
      const scheduledAt = typeof rec.scheduled_at === "string" ? rec.scheduled_at : "";
      if (!scheduledAt || seen.has(scheduledAt)) continue;
      seen.add(scheduledAt);
      slots.push({
        doctor_name: typeof rec.doctor_name === "string" ? rec.doctor_name : undefined,
        scheduled_at: scheduledAt,
        is_alternative: tool === "create_pending_booking",
      });
    }
  }
  return slots.slice(0, 6);
}

const SUGGESTED_QUESTIONS: Record<ChatLang, string[]> = {
  en: [
    "Show me cardiologists",
    "I want to book an appointment",
    "What documents are needed for registration?",
    "What are the ICU visiting hours?",
    "Where is the Cardiology department located?",
    "What happens after discharge?",
    "When is my follow-up?",
  ],
  hi: [
    "कार्डियोलॉजिस्ट डॉक्टर दिखाएं",
    "पंजीकरण के लिए क्या दस्तावेज़ चाहिए?",
    "आईसीयू मिलने का समय क्या है?",
    "कार्डियोलॉजी विभाग कहाँ है?",
  ],
  kn: [
    "ಹೃದ್ರೋಗ ತಜ್ಞ ವೈದ್ಯರನ್ನು ತೋರಿಸಿ",
    "ನೋಂದಣಿಗೆ ಯಾವ ದಾಖಲೆಗಳು ಬೇಕು?",
    "ಐಸಿಯು ಭೇಟಿ ಸಮಯ ಏನು?",
    "ಹೃದ್ರೋಗ ವಿಭಾಗ ಎಲ್ಲಿದೆ?",
  ],
  bn: [
    "কার্ডিওলজিস্ট ডাক্তার দেখান",
    "নিবন্ধনের জন্য কী নথিপত্র প্রয়োজন?",
    "আইসিইউ সাক্ষাতের সময় কখন?",
    "কার্ডিওলজি বিভাগ কোথায়?",
  ],
};

export function AssistantChatPage() {
  const [language, setLanguage] = useState<ChatLang>("en");
  const [conversation, setConversation] = useState<AIConversationRead | null>(null);
  const [messages, setMessages] = useState<AIMessageRead[]>([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(true);
  const [typing, setTyping] = useState(false);
  const [interactionMode, setInteractionMode] = useState<"text" | "voice">("text");
  const [recording, setRecording] = useState(false);
  const [transcribing, setTranscribing] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [autoSpeak, setAutoSpeak] = useState(true);
  const [activityStatus, setActivityStatus] = useState<string[]>([]);
  const [voiceNote, setVoiceNote] = useState<string | null>(null);
  const [busyProposalId, setBusyProposalId] = useState<string | null>(null);
  const [journey, setJourney] = useState<PatientJourneyRead | null>(null);
  const [nextAppt, setNextAppt] = useState<AppointmentRead | null>(null);
  const [latestReg, setLatestReg] = useState<RegistrationRead | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const bottomRef = useRef<HTMLDivElement>(null);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const audioRef = useRef<HTMLAudioElement | null>(null);

  const loadContext = useCallback(async () => {
    const [jRes, aRes, rRes] = await Promise.allSettled([
      api.journeys.current(),
      api.appointments.list(),
      api.registrations.list(),
    ]);
    const activeJ = jRes.status === "fulfilled" ? jRes.value : null;
    setJourney(activeJ);
    if (aRes.status === "fulfilled") {
      setNextAppt(
        aRes.value.find((a) => a.status === "confirmed" || a.status === "pending") || null
      );
    }
    if (rRes.status === "fulfilled") {
      setLatestReg(rRes.value[0] || null);
    }
    return activeJ;
  }, []);

  useEffect(() => {
    let active = true;
    (async () => {
      setLoading(true);
      setError(null);
      try {
        const [activeJ, profileRes] = await Promise.all([
          loadContext(),
          api.patients.me().catch(() => null),
        ]);
        const initialPref = profileRes ? toSupportedLang(profileRes.preferred_language) : undefined;
        const conv = await api.assistant.createOrResume({
          journey_id: activeJ?.id || null,
          language: initialPref ?? null,
        });
        if (!active) return;
        setConversation(conv);
        setLanguage(toSupportedLang(conv.language));
        const hist = await api.assistant.messages(conv.id);
        if (active) setMessages(hist);
      } catch (err) {
        if (active) {
          setError(
            err instanceof ApiError
              ? err.detail
              : "Could not initialize AI assistant conversation."
          );
        }
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
      if (audioRef.current) {
        audioRef.current.pause();
        audioRef.current = null;
      }
      if (typeof window !== "undefined" && "speechSynthesis" in window) {
        window.speechSynthesis.cancel();
      }
    };
  }, [loadContext]);

  const stopSpeaking = useCallback(() => {
    if (audioRef.current) {
      audioRef.current.pause();
      audioRef.current.currentTime = 0;
      audioRef.current = null;
    }
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }
    setSpeaking(false);
  }, []);

  const playAssistantAudio = useCallback(
    async (audio: VoiceSynthesizeResponse | null | undefined, fallbackText: string, lang: string) => {
      stopSpeaking();
      if (audio && audio.content_type.startsWith("audio/") && typeof Audio !== "undefined") {
        try {
          const el = new Audio(`data:${audio.content_type};base64,${audio.audio_base64}`);
          audioRef.current = el;
          el.onended = () => setSpeaking(false);
          el.onerror = () => setSpeaking(false);
          setSpeaking(true);
          await el.play();
          return;
        } catch {
          setSpeaking(false);
        }
      }
      if (typeof window !== "undefined" && "speechSynthesis" in window) {
        const utt = new SpeechSynthesisUtterance(fallbackText);
        const localeMap: Record<string, string> = {
          en: "en-IN",
          hi: "hi-IN",
          kn: "kn-IN",
          bn: "bn-IN",
        };
        utt.lang = localeMap[lang] || "en-IN";
        utt.onend = () => setSpeaking(false);
        utt.onerror = () => setSpeaking(false);
        setSpeaking(true);
        window.speechSynthesis.speak(utt);
      }
    },
    [stopSpeaking]
  );

  const speakMessage = async (text: string, msgLang: string) => {
    try {
      const synth = await api.assistant.synthesizeVoice({ text, language: msgLang });
      await playAssistantAudio(synth, text, msgLang);
    } catch {
      await playAssistantAudio(null, text, msgLang);
    }
  };

  const handleLanguageChange = async (nextLang: ChatLang) => {
    setLanguage(nextLang);
    try {
      await api.patients.updateMe({ preferred_language: nextLang }).catch(() => null);
      const updated = await api.assistant.createOrResume({
        journey_id: journey?.id || null,
        language: nextLang,
      });
      setConversation(updated);
    } catch {
      // Language state stays synced on next sent turn.
    }
  };

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, typing]);

  const sendText = async (text: string) => {
    const trimmed = text.trim();
    if (!trimmed || !conversation || typing) return;
    setError(null);
    setSuccess(null);
    setInput("");
    setVoiceNote(null);
    setActivityStatus([]);
    setTyping(true);
    try {
      const turn = await api.assistant.sendMessage(conversation.id, {
        content: trimmed,
        language,
      });
      setConversation(turn.conversation);
      setMessages((prev) => [...prev, turn.user_message, turn.assistant_message]);
      setActivityStatus(turn.activity_status || []);
      void loadContext();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to get assistant response.");
    } finally {
      setTyping(false);
    }
  };

  const handleVoiceAudioBlob = async (blob: Blob) => {
    if (!conversation) return;
    setTranscribing(true);
    setError(null);
    setSuccess(null);
    setVoiceNote(null);
    try {
      const audio_base64 = await blobToBase64(blob);
      const res = await api.assistant.sendVoice(conversation.id, {
        audio_base64,
        mime_type: blob.type || "audio/webm",
        filename: "patient_voice.webm",
        language,
      });
      if (res.transcription.transcript) {
        setVoiceNote(
          `Transcript (${Math.round(res.transcription.confidence * 100)}% confidence): "${res.transcription.transcript}"`
        );
      }
      if (res.turn) {
        setConversation(res.turn.conversation);
        setMessages((prev) => [...prev, res.turn!.user_message, res.turn!.assistant_message]);
        setActivityStatus(res.turn.activity_status || []);
        void loadContext();
        if (autoSpeak) {
          void playAssistantAudio(
            res.assistant_audio,
            res.turn.assistant_message.content,
            res.turn.assistant_message.detected_language
          );
        }
      } else if (res.voice_clarification_required && res.clarification_message) {
        setError(res.clarification_message);
        if (autoSpeak) {
          void playAssistantAudio(res.assistant_audio, res.clarification_message, language);
        }
      }
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.detail
          : "Voice processing failed. Please try typing your message."
      );
    } finally {
      setTranscribing(false);
    }
  };

  const startRecording = async () => {
    if (!conversation || recording || transcribing || typing) return;
    setError(null);
    setVoiceNote(null);
    if (typeof navigator === "undefined" || !navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") {
      setError("Microphone recording is unavailable in this browser. Please type your request.");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      streamRef.current = stream;
      chunksRef.current = [];
      const recorder = new MediaRecorder(stream);
      recorderRef.current = recorder;
      recorder.ondataavailable = (ev) => {
        if (ev.data && ev.data.size > 0) chunksRef.current.push(ev.data);
      };
      recorder.onstop = () => {
        const mimeType = recorder.mimeType || "audio/webm";
        const blob = new Blob(chunksRef.current, { type: mimeType });
        streamRef.current?.getTracks().forEach((t) => t.stop());
        streamRef.current = null;
        setRecording(false);
        void handleVoiceAudioBlob(blob);
      };
      recorder.start();
      setRecording(true);
    } catch {
      setError("Microphone permission was denied or unavailable. Please type your message.");
      setRecording(false);
    }
  };

  const stopRecording = () => {
    if (recorderRef.current && recorderRef.current.state !== "inactive") {
      recorderRef.current.stop();
    } else {
      setRecording(false);
    }
  };

  const handleConfirm = async (proposalId: string) => {
    setBusyProposalId(proposalId);
    setError(null);
    setSuccess(null);
    try {
      const updated = await api.assistant.confirmProposal(proposalId);
      setMessages((prev) =>
        prev.map((m) =>
          m.action_proposal?.id === proposalId ? { ...m, action_proposal: updated } : m
        )
      );
      setSuccess("Action confirmed and executed via validated backend service.");
      await loadContext();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not confirm proposed action.");
    } finally {
      setBusyProposalId(null);
    }
  };

  const handleReject = async (proposalId: string) => {
    setBusyProposalId(proposalId);
    setError(null);
    try {
      const updated = await api.assistant.rejectProposal(proposalId);
      setMessages((prev) =>
        prev.map((m) =>
          m.action_proposal?.id === proposalId ? { ...m, action_proposal: updated } : m
        )
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not reject proposal.");
    } finally {
      setBusyProposalId(null);
    }
  };

  const handleInterrupt = async () => {
    if (!conversation) return;
    setError(null);
    try {
      const updated = await api.assistant.interrupt(conversation.id);
      setConversation(updated);
      setSuccess("Conversation paused. Sending a new message or logging back in will resume it.");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not pause conversation.");
    }
  };

  if (loading) return <LoadingState message="Loading AI journey assistant..." />;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border bg-white p-4">
        <div>
          <h1 className="flex items-center gap-2 text-lg font-bold text-slate-900">
            <Bot className="h-5 w-5 text-primary" />
            Multilingual AI Journey Assistant
          </h1>
          <p className="text-xs text-muted-foreground">
            Persistent, tool-grounded assistant with explicit confirmation before bookings.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-md border bg-slate-50 p-0.5 text-xs" role="group" aria-label="Interaction mode">
            <button
              type="button"
              onClick={() => setInteractionMode("text")}
              className={`flex items-center gap-1 rounded px-2 py-1 ${
                interactionMode === "text" ? "bg-white font-semibold shadow-sm" : "text-slate-600"
              }`}
            >
              <MessageSquare className="h-3.5 w-3.5" /> Text
            </button>
            <button
              type="button"
              onClick={() => setInteractionMode("voice")}
              className={`flex items-center gap-1 rounded px-2 py-1 ${
                interactionMode === "voice" ? "bg-white font-semibold shadow-sm" : "text-slate-600"
              }`}
            >
              <Mic className="h-3.5 w-3.5" /> Voice
            </button>
          </div>
          <Badge variant={conversation?.status === "interrupted" ? "warning" : "success"}>
            {conversation?.status || "ready"}
          </Badge>
          <div className="flex items-center gap-1">
            <Globe className="h-3.5 w-3.5 text-muted-foreground" />
            <select
              aria-label="Assistant language"
              value={language}
              onChange={(e) => handleLanguageChange(e.target.value as ChatLang)}
              className="h-8 rounded-md border border-input bg-background px-2 text-xs"
            >
              <option value="en">English (EN)</option>
              <option value="hi">हिन्दी (HI)</option>
              <option value="kn">ಕನ್ನಡ (KN)</option>
              <option value="bn">বাংলা (BN)</option>
            </select>
          </div>
          {speaking && (
            <Button
              size="sm"
              variant="destructive"
              onClick={stopSpeaking}
              aria-label="Stop speaking"
              className="gap-1"
            >
              <VolumeX className="h-3.5 w-3.5" /> Stop Speaking
            </Button>
          )}
          <Button
            size="sm"
            variant={autoSpeak ? "secondary" : "outline"}
            onClick={() => setAutoSpeak((prev) => !prev)}
            aria-label="Toggle voice playback"
            className="gap-1"
          >
            <Volume2 className="h-3.5 w-3.5" /> {autoSpeak ? "Audio On" : "Muted"}
          </Button>
          {conversation?.status === "active" && (
            <Button size="sm" variant="outline" onClick={handleInterrupt} className="gap-1">
              <PauseCircle className="h-3.5 w-3.5" /> Pause Chat
            </Button>
          )}
        </div>
      </div>

      <ErrorAlert message={error} />
      <SuccessAlert message={success} />

      <div className="flex flex-wrap items-center gap-2 rounded-md border bg-sky-50 px-3 py-2 text-xs text-sky-900">
        <Info className="h-4 w-4 shrink-0 text-primary" />
        <span>
          <strong>Live Journey Context:</strong> Stage:{" "}
          <span className="font-semibold">{journey ? journey.current_stage : "None"}</span> · Next
          Appointment:{" "}
          <span className="font-semibold">
            {nextAppt ? new Date(nextAppt.scheduled_at).toLocaleString() : "None"}
          </span>{" "}
          · Registration:{" "}
          <span className="font-semibold">
            {latestReg ? latestReg.verification_status : "Not submitted"}
          </span>
        </span>
      </div>

      <Card className="flex h-[560px] flex-col">
        <CardHeader className="border-b py-3">
          <CardTitle className="flex items-center gap-2 text-xs font-medium text-muted-foreground">
            <Sparkles className="h-3.5 w-3.5 text-primary" />
            Suggested Questions
          </CardTitle>
          <div className="flex flex-wrap gap-1.5 pt-1">
            {SUGGESTED_QUESTIONS[language].map((q) => (
              <button
                key={q}
                type="button"
                onClick={() => sendText(q)}
                className="rounded-full border bg-slate-50 px-3 py-1 text-xs text-slate-700 hover:bg-accent"
              >
                {q}
              </button>
            ))}
          </div>
        </CardHeader>

        <CardContent className="flex flex-1 flex-col overflow-hidden p-4">
          <div className="flex-1 space-y-3 overflow-y-auto pr-1">
            {messages.length === 0 && (
              <div className="rounded-md bg-slate-50 p-4 text-xs text-muted-foreground">
                Ask about doctors, open appointment slots, registration documents, queue position,
                or follow-ups. Any appointment booking requires your explicit confirmation.
              </div>
            )}

            {messages.map((msg) => {
              const proposal = msg.action_proposal;
              const toolBadges =
                msg.sender === "assistant"
                  ? Array.from(
                      new Set(
                        (msg.tool_results_json || [])
                          .map((tr) => (typeof tr.tool === "string" ? tr.tool : ""))
                          .filter((t) => Boolean(t && TOOL_BADGE_LABELS[t]))
                      )
                    )
                  : [];
              const interactiveSlots = extractInteractiveSlots(msg);
              return (
                <div
                  key={msg.id}
                  className={`flex flex-col ${
                    msg.sender === "patient" ? "items-end" : "items-start"
                  }`}
                >
                  <div
                    className={`max-w-[85%] rounded-lg px-3.5 py-2.5 text-sm ${
                      msg.sender === "patient"
                        ? "bg-primary text-primary-foreground"
                        : msg.safety_flagged
                          ? "border border-amber-300 bg-amber-50 text-amber-950"
                          : "border bg-white text-slate-900"
                    }`}
                  >
                    {msg.safety_flagged && (
                      <div className="mb-1 flex items-center gap-1 text-xs font-semibold text-amber-800">
                        <AlertTriangle className="h-3.5 w-3.5" /> Clinical Safety Escalation
                      </div>
                    )}
                    {toolBadges.length > 0 && (
                      <div className="mb-1.5 flex flex-wrap gap-1">
                        {toolBadges.map((toolName) => (
                          <span
                            key={toolName}
                            className="rounded-full bg-slate-100 px-2 py-0.5 text-[10px] font-medium text-slate-600"
                          >
                            {TOOL_BADGE_LABELS[toolName]}
                          </span>
                        ))}
                      </div>
                    )}
                    <p className="whitespace-pre-wrap">{msg.content}</p>
                    {msg.citations && msg.citations.length > 0 && (
                      <div className="mt-2.5 space-y-1 border-t pt-2 text-[11px] text-slate-600">
                        <div className="flex items-center gap-1 font-semibold text-slate-700">
                          <BookOpen className="h-3 w-3 text-primary" /> Verified Hospital Sources
                        </div>
                        {msg.citations.map((cit, idx) => (
                          <div
                            key={`${cit.document_id}-${cit.chunk_index}-${idx}`}
                            className="rounded bg-slate-50 px-2 py-1"
                          >
                            <span className="font-medium text-slate-800">{cit.title}</span>
                            {cit.section_heading ? ` · ${cit.section_heading}` : ""} (
                            {cit.source_key}, match {Math.round(cit.similarity_score * 100)}%)
                          </div>
                        ))}
                      </div>
                    )}
                  </div>

                  {interactiveSlots.length > 0 && (
                    <div className="mt-2 w-full max-w-[85%] rounded-md border bg-sky-50/70 p-2.5 text-xs">
                      <div className="mb-1.5 font-semibold text-slate-800">
                        {interactiveSlots[0]?.is_alternative
                          ? "Alternative Available Slots"
                          : "Available Appointment Slots"}
                      </div>
                      <div className="flex flex-wrap gap-1.5">
                        {interactiveSlots.map((slot) => {
                          const label = `${slot.doctor_name ? `${slot.doctor_name} · ` : ""}${new Date(
                            slot.scheduled_at
                          ).toLocaleString()}`;
                          return (
                            <Button
                              key={slot.scheduled_at}
                              type="button"
                              size="sm"
                              variant="outline"
                              disabled={typing}
                              onClick={() =>
                                void sendText(
                                  `Book the ${slot.doctor_name ? `${slot.doctor_name} ` : ""}slot at ${slot.scheduled_at}`
                                )
                              }
                              className="h-auto bg-white px-2.5 py-1 text-xs"
                            >
                              {label}
                            </Button>
                          );
                        })}
                      </div>
                    </div>
                  )}

                  {proposal && (
                    <div className="mt-2 w-full max-w-[85%] rounded-md border border-primary/30 bg-primary/5 p-3 text-xs">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-semibold text-slate-900">{proposal.summary}</span>
                        <Badge
                          variant={
                            proposal.status === "executed"
                              ? "success"
                              : proposal.status === "rejected" || proposal.status === "failed"
                                ? "destructive"
                                : "warning"
                          }
                        >
                          {proposal.status}
                        </Badge>
                      </div>
                      {proposal.status === "pending" && (
                        <div className="mt-2.5 flex gap-2">
                          <Button
                            size="sm"
                            disabled={busyProposalId === proposal.id}
                            onClick={() => handleConfirm(proposal.id)}
                            className="gap-1"
                          >
                            <Check className="h-3.5 w-3.5" /> {getProposalConfirmLabel(proposal.action_type)}
                          </Button>
                          <Button
                            size="sm"
                            variant="outline"
                            disabled={busyProposalId === proposal.id}
                            onClick={() => handleReject(proposal.id)}
                            className="gap-1"
                          >
                            <X className="h-3.5 w-3.5" /> Cancel
                          </Button>
                        </div>
                      )}
                    </div>
                  )}

                  <div className="mt-1 flex items-center gap-2 text-[10px] text-muted-foreground">
                    <span>
                      {msg.sender === "patient" ? "You" : "Assistant"} ·{" "}
                      {msg.detected_language.toUpperCase()}
                      {msg.intent ? ` · ${msg.intent}` : ""} ·{" "}
                      {new Date(msg.created_at).toLocaleTimeString()}
                    </span>
                    {msg.sender === "assistant" && (
                      <button
                        type="button"
                        onClick={() => void speakMessage(msg.content, msg.detected_language)}
                        aria-label="Play response audio"
                        className="inline-flex items-center gap-0.5 text-primary hover:underline"
                      >
                        <Volume2 className="h-3 w-3" /> Listen
                      </button>
                    )}
                  </div>
                </div>
              );
            })}

            {(typing || transcribing || recording) && (
              <div className="space-y-1.5 text-xs text-muted-foreground">
                <div className="flex items-center gap-2">
                  {recording ? (
                    <>
                      <span className="inline-block h-2.5 w-2.5 animate-ping rounded-full bg-rose-500" />
                      <span className="font-medium text-rose-700">Listening... Speak into your microphone</span>
                    </>
                  ) : transcribing ? (
                    <>
                      <Loader2 className="h-3.5 w-3.5 animate-spin text-primary" />
                      <span>Transcribing your speech and routing to agent...</span>
                    </>
                  ) : (
                    <>
                      <span className="inline-block h-2 w-2 animate-bounce rounded-full bg-primary" />
                      <span>Agent is thinking...</span>
                    </>
                  )}
                </div>
              </div>
            )}
            {activityStatus.length > 0 && (
              <div className="flex flex-wrap gap-1.5 pt-1" aria-label="Agent activity status">
                {activityStatus.map((step) => (
                  <Badge key={step} variant="outline" className="text-[11px]">
                    {step}
                  </Badge>
                ))}
              </div>
            )}
            {voiceNote && (
              <div className="rounded bg-slate-50 px-2.5 py-1.5 text-xs text-slate-600">
                {voiceNote}
              </div>
            )}
            <div ref={bottomRef} />
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              sendText(input);
            }}
            className="mt-3 flex flex-wrap gap-2 border-t pt-3"
          >
            <Input
              aria-label="Message input"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder={
                interactionMode === "voice"
                  ? "Use microphone or type a message..."
                  : "Ask about appointments, doctors, registration, queue, or follow-ups..."
              }
              disabled={typing || transcribing || !conversation}
              className="min-w-[200px] flex-1"
            />
            {recording ? (
              <Button
                type="button"
                variant="destructive"
                onClick={stopRecording}
                aria-label="Stop recording"
                className="gap-1.5"
              >
                <Square className="h-4 w-4" /> Stop
              </Button>
            ) : (
              <Button
                type="button"
                variant={interactionMode === "voice" ? "default" : "outline"}
                disabled={typing || transcribing || !conversation}
                onClick={startRecording}
                aria-label="Start voice recording"
                className="gap-1.5"
              >
                <Mic className="h-4 w-4" /> Speak
              </Button>
            )}
            <Button
              type="submit"
              disabled={typing || transcribing || !input.trim() || !conversation}
              className="gap-1.5"
            >
              <Send className="h-4 w-4" /> Send
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}
