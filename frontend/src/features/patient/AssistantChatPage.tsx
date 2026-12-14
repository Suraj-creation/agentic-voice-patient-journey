import {
  AlertTriangle,
  BookOpen,
  Bot,
  Check,
  Globe,
  Info,
  PauseCircle,
  Send,
  Sparkles,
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
} from "@/types/api";

type ChatLang = "en" | "hi" | "kn" | "bn";

const SUPPORTED_CHAT_LANGS: readonly ChatLang[] = ["en", "hi", "kn", "bn"];

function toSupportedLang(code?: string | null): ChatLang {
  if (code && SUPPORTED_CHAT_LANGS.includes(code as ChatLang)) {
    return code as ChatLang;
  }
  return "en";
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
  const [busyProposalId, setBusyProposalId] = useState<string | null>(null);
  const [journey, setJourney] = useState<PatientJourneyRead | null>(null);
  const [nextAppt, setNextAppt] = useState<AppointmentRead | null>(null);
  const [latestReg, setLatestReg] = useState<RegistrationRead | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const bottomRef = useRef<HTMLDivElement>(null);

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
    };
  }, [loadContext]);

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
    setTyping(true);
    try {
      const turn = await api.assistant.sendMessage(conversation.id, {
        content: trimmed,
        language,
      });
      setConversation(turn.conversation);
      setMessages((prev) => [...prev, turn.user_message, turn.assistant_message]);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to get assistant response.");
    } finally {
      setTyping(false);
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
                            <Check className="h-3.5 w-3.5" /> Confirm Booking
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

                  <span className="mt-1 text-[10px] text-muted-foreground">
                    {msg.sender === "patient" ? "You" : "Assistant"} ·{" "}
                    {msg.detected_language.toUpperCase()}
                    {msg.intent ? ` · ${msg.intent}` : ""} ·{" "}
                    {new Date(msg.created_at).toLocaleTimeString()}
                  </span>
                </div>
              );
            })}

            {typing && (
              <div className="flex items-center gap-2 text-xs text-muted-foreground">
                <span className="inline-block h-2 w-2 animate-bounce rounded-full bg-primary" />
                Assistant is thinking...
              </div>
            )}
            <div ref={bottomRef} />
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              sendText(input);
            }}
            className="mt-3 flex gap-2 border-t pt-3"
          >
            <Input
              aria-label="Message input"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="Ask about appointments, doctors, registration, queue, or follow-ups..."
              disabled={typing || !conversation}
            />
            <Button type="submit" disabled={typing || !input.trim() || !conversation} className="gap-1.5">
              <Send className="h-4 w-4" /> Send
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}
