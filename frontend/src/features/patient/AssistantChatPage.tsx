import { Badge } from "@astryxdesign/core/Badge";
import { Banner } from "@astryxdesign/core/Banner";
import { Button } from "@astryxdesign/core/Button";
import { Dialog, DialogHeader } from "@astryxdesign/core/Dialog";
import { IconButton } from "@astryxdesign/core/IconButton";
import { Spinner } from "@astryxdesign/core/Spinner";
import { Text } from "@astryxdesign/core/Text";
import { TextArea } from "@astryxdesign/core/TextArea";
import { MapPin, SendHorizontal } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";

import { ApiError, api } from "@/api/client";
import type { AIConversationRead, AIMessageRead, VoiceConsentRead } from "@/types/api";

import { ProposalCard } from "./assistant/ProposalCard";
import { RecordCards } from "./assistant/RecordCards";
import {
  UNCLEAR_SPEECH_MESSAGE,
  VoiceConsentRequiredError,
  useRealtimeVoice,
} from "./assistant/useRealtimeVoice";
import { VoiceControls } from "./assistant/VoiceControls";

const STARTERS = ["Show me cardiologists", "I want to book an appointment", "When is my follow-up?"];

function formatTime(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? ""
    : d.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
}

function patientReply(content: string): string {
  // Older conversations stored headings and failed intermediate searches in the reply.
  const plain = content.split(/\n\n+/).flatMap((part) => {
    if (/^\d+\. Lookup\nI couldn't verify this from hospital information\.$/.test(part)) return [];
    return [part.replace(/^\d+\. (Lookup|Confirmation needed|Hospital information|Doctor and department|Directions|Open times)\n/, "")];
  });
  return plain.join("\n\n") || "Could you tell me which hospital service or record you need?";
}

function errorText(err: unknown, fallback: string): string {
  return err instanceof ApiError ? err.detail : fallback;
}

function UserBubble({ text, sending }: { text: string; sending?: boolean }) {
  return (
    <div className="flex flex-col items-end">
      <div
        className={`max-w-[85%] whitespace-pre-wrap rounded-2xl rounded-br-md bg-[var(--brand-accent)] px-4 py-2.5 text-[15px] leading-relaxed text-white sm:max-w-[75%] ${
          sending ? "opacity-80" : ""
        }`}
      >
        {text}
      </div>
    </div>
  );
}

export function AssistantChatPage() {
  const [conversation, setConversation] = useState<AIConversationRead | null>(null);
  const [messages, setMessages] = useState<AIMessageRead[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [input, setInput] = useState("");
  const [pendingUser, setPendingUser] = useState<string | null>(null);
  const [working, setWorking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [announce, setAnnounce] = useState("");
  const [busyProposalId, setBusyProposalId] = useState<string | null>(null);

  const [consent, setConsent] = useState<VoiceConsentRead | null>(null);
  const [consentOpen, setConsentOpen] = useState(false);
  const [consentBusy, setConsentBusy] = useState(false);
  const [consentError, setConsentError] = useState<string | null>(null);
  const [preparingVoice, setPreparingVoice] = useState(false);
  const [unreadCount, setUnreadCount] = useState(0);

  const scrollRef = useRef<HTMLDivElement>(null);
  const composerRef = useRef<HTMLFormElement>(null);
  const workingRef = useRef(false);
  const conversationRef = useRef<AIConversationRead | null>(null);
  conversationRef.current = conversation;

  const load = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    try {
      const journey = await api.journeys.current().catch(() => null);
      const conv = await api.assistant.createOrResume({ journey_id: journey?.id ?? null });
      setConversation(conv);
      setMessages(await api.assistant.messages(conv.id));
    } catch (err) {
      setLoadError(errorText(err, "We could not open your conversation. Please try again."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
    // Know whether voice is on so the patient can turn it off from the header.
    api.assistant.voiceConsent().then(setConsent).catch(() => undefined);
    // Care-team replies waiting for the patient (a quiet chip, never a blocker).
    api.care
      .unread()
      .then((items) => setUnreadCount(items.length))
      .catch(() => undefined);
  }, [load]);

  useEffect(() => {
    const el = scrollRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [messages, pendingUser, working, loading]);

  /** Send one patient turn to the hospital agent (typed or spoken). */
  const runTurn = useCallback(async (text: string, channel: "text" | "voice" = "text"): Promise<string> => {
    const conv = conversationRef.current;
    if (!conv) throw new Error("No conversation");
    setError(null);
    setNotice(null);
    setPendingUser(text);
    workingRef.current = true;
    setWorking(true);
    try {
      const turn = await api.assistant.sendMessage(conv.id, { content: text, channel });
      setConversation(turn.conversation);
      setMessages((prev) => [...prev, turn.user_message, turn.assistant_message]);
      // A turn can resolve an earlier proposal (e.g. a spoken "yes, book it"); re-read the
      // server's view so stale Confirm buttons disappear without a page reload.
      void api.assistant
        .messages(conv.id)
        .then((fresh) => {
          // Ignore a stale read that predates this turn.
          if (fresh.some((m) => m.id === turn.assistant_message.id)) setMessages(fresh);
        })
        .catch(() => undefined);
      return turn.assistant_message.content;
    } catch (err) {
      setError(errorText(err, "We could not reach the hospital assistant. Please try again."));
      throw err;
    } finally {
      workingRef.current = false;
      setWorking(false);
      setPendingUser(null);
    }
  }, []);

  const sendTyped = async (raw: string) => {
    const text = raw.trim();
    if (!text || !conversation || workingRef.current) return;
    setInput("");
    try {
      await runTurn(text);
    } catch {
      setInput(text);
    }
  };

  const voice = useRealtimeVoice(conversation?.id ?? null, {
    onTranscript: (text) => setPendingUser(text),
    onUtterance: (utterance: string) => runTurn(utterance, "voice"),
    onUnclear: (transcript) => {
      setPendingUser(null);
      setNotice(UNCLEAR_SPEECH_MESSAGE);
      if (transcript) setInput(transcript);
      composerRef.current?.querySelector("textarea")?.focus();
    },
  });

  const beginVoice = async () => {
    try {
      await voice.start();
    } catch (err) {
      if (err instanceof VoiceConsentRequiredError) {
        try {
          setConsent(await api.assistant.voiceConsent());
        } catch {
          /* the dialog below falls back to the last known notice */
        }
        setConsentError(null);
        setConsentOpen(true);
      }
    }
  };

  const handleTalk = async () => {
    if (!conversation || voice.state !== "idle" || preparingVoice) return;
    setError(null);
    setNotice(null);
    voice.clearError();
    setPreparingVoice(true);
    try {
      let current = consent;
      if (!current) {
        try {
          current = await api.assistant.voiceConsent();
          setConsent(current);
        } catch (err) {
          setError(errorText(err, "Voice is unavailable right now. You can still type your message."));
          return;
        }
      }
      if (!current.granted) {
        setConsentError(null);
        setConsentOpen(true);
        return;
      }
      await beginVoice();
    } finally {
      setPreparingVoice(false);
    }
  };

  const answerConsent = async (granted: boolean) => {
    if (!granted) {
      setConsentOpen(false);
      return;
    }
    if (!consent || consentBusy) return;
    setConsentBusy(true);
    setConsentError(null);
    try {
      const updated = await api.assistant.updateVoiceConsent(consent.notice_id, true);
      setConsent(updated);
      if (!updated.granted) {
        setConsentError("We could not save your choice. Please try again.");
        return;
      }
      setConsentOpen(false);
      setPreparingVoice(true);
      try {
        await beginVoice();
      } finally {
        setPreparingVoice(false);
      }
    } catch (err) {
      setConsentError(errorText(err, "We could not save your choice. Please try again."));
    } finally {
      setConsentBusy(false);
    }
  };

  const turnOffVoice = async () => {
    if (!consent) return;
    voice.stop();
    try {
      setConsent(await api.assistant.updateVoiceConsent(consent.notice_id, false));
      setAnnounce("Voice is off. You can keep typing.");
    } catch (err) {
      setError(errorText(err, "We could not turn voice off. Please try again."));
    }
  };

  const updateProposal = (updated: AIMessageRead["action_proposal"]) =>
    setMessages((prev) =>
      prev.map((m) => (m.action_proposal?.id === updated?.id ? { ...m, action_proposal: updated } : m))
    );

  const handleConfirm = async (proposalId: string) => {
    setBusyProposalId(proposalId);
    setError(null);
    try {
      const updated = await api.assistant.confirmProposal(proposalId);
      updateProposal(updated);
      setAnnounce(updated.status === "executed" ? "Confirmed." : "This could not be completed.");
    } catch (err) {
      setError(errorText(err, "We could not confirm that. Please try again."));
    } finally {
      setBusyProposalId(null);
    }
  };

  const handleReject = async (proposalId: string) => {
    setBusyProposalId(proposalId);
    setError(null);
    try {
      updateProposal(await api.assistant.rejectProposal(proposalId));
      setAnnounce("Cancelled. Nothing was changed.");
    } catch (err) {
      setError(errorText(err, "We could not cancel that. Please try again."));
    } finally {
      setBusyProposalId(null);
    }
  };

  const banner = voice.error ?? error;
  const showWorking = working || voice.state === "processing";
  const voiceBusy = voice.state !== "idle";

  if (loading) {
    return (
      <div className="flex h-full min-h-[24rem] items-center justify-center">
        <Spinner size="lg" label="Opening your conversation" />
      </div>
    );
  }

  if (loadError) {
    return (
      <div className="mx-auto flex h-full max-w-md flex-col items-center justify-center gap-4 p-6 text-center">
        <Text type="large" weight="semibold">
          Care Assistant is not available
        </Text>
        <Text type="supporting">{loadError}</Text>
        <Button variant="primary" label="Try again" onClick={() => void load()} />
      </div>
    );
  }

  return (
    <div className="flex h-full min-h-0 flex-col bg-white">
      <header className="flex items-center justify-between gap-3 border-b border-slate-200 px-4 py-3 sm:px-6">
        <h1 className="text-lg font-semibold text-slate-900">Care Assistant</h1>
        {consent?.granted && (
          <Button variant="ghost" size="sm" label="Turn off voice" onClick={() => void turnOffVoice()} />
        )}
      </header>

      {unreadCount > 0 && (
        <div
          role="status"
          className="flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-slate-200 bg-slate-50 px-4 py-2 text-sm text-slate-700 sm:px-6"
        >
          <span>
            You have {unreadCount} new {unreadCount === 1 ? "message" : "messages"} from your care team
          </span>
          <button
            type="button"
            disabled={working}
            onClick={() => {
              setUnreadCount(0);
              void sendTyped("Read my new messages");
            }}
            className="cursor-pointer rounded-full border border-slate-300 bg-white px-3 py-1 text-[13px] font-semibold text-slate-800 hover:bg-slate-100 disabled:opacity-50"
          >
            Read them
          </button>
        </div>
      )}

      <div ref={scrollRef} className="min-h-0 flex-1 overflow-y-auto px-4 sm:px-6">
        <div
          role="log"
          aria-label="Conversation"
          aria-live="polite"
          aria-relevant="additions text"
          className="mx-auto flex max-w-3xl flex-col gap-5 py-5"
        >
          {messages.length === 0 && !pendingUser && (
            <div className="flex flex-col items-start gap-4 py-6">
              <p className="text-xl font-semibold text-slate-900">How can I help today?</p>
              <div className="flex flex-wrap gap-2">
                {STARTERS.map((q) => (
                  <Button
                    key={q}
                    variant="secondary"
                    size="sm"
                    label={q}
                    isDisabled={working}
                    onClick={() => void sendTyped(q)}
                  />
                ))}
              </div>
            </div>
          )}

          {messages.map((msg) => {
            if (msg.sender === "patient") {
              return <UserBubble key={msg.id} text={msg.content} />;
            }
            const slots = msg.action_proposal ? [] : (msg.offered_slots ?? []);
            const sources = Array.from(new Set((msg.citations || []).map((c) => c.title)));
            const rooms = Array.from(new Set(msg.content.match(/\b[A-D]-(?:\d{3}|B\d{2})\b/g) ?? []));
            const floor = msg.content.match(/^(?:On the|Doctors listed on the) (\d+)(?:st|nd|rd|th) Floor:/i)?.[1];
            const campusDirectory = msg.content.startsWith("The directory covers ");
            return (
              <div key={msg.id} className="flex flex-col items-start gap-2">
                <div
                  className={`max-w-[85%] whitespace-pre-wrap rounded-2xl rounded-bl-md border px-4 py-2.5 text-[15px] leading-relaxed text-slate-900 sm:max-w-[75%] ${
                    msg.safety_flagged ? "border-amber-300 bg-amber-50" : "border-slate-200 bg-slate-50"
                  }`}
                >
                  {msg.safety_flagged && (
                    <div className="mb-1.5">
                      <Badge variant="warning" label="Safety notice" />
                    </div>
                  )}
                  {patientReply(msg.content)}
                </div>
                {(floor || campusDirectory) && (
                  <a href={floor ? "/hospital-map?floor=" + floor : "/hospital-map"}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-brand-200 bg-brand-50 px-2.5 py-1.5 text-xs font-semibold text-brand-800">
                    <MapPin className="h-3.5 w-3.5" aria-hidden="true" />
                    {floor ? "View this floor on the map" : "Open hospital map"}
                  </a>
                )}
                {!floor && !campusDirectory && rooms.length > 0 && (
                  <div className="flex max-w-[85%] flex-wrap gap-2 sm:max-w-[75%]">
                    {rooms.map((room) => (
                      <a key={room} href={`/hospital-map?room=${room}`}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-brand-200 bg-brand-50 px-2.5 py-1.5 text-xs font-semibold text-brand-800">
                        <MapPin className="h-3.5 w-3.5" aria-hidden="true" /> Map room {room}
                      </a>
                    ))}
                  </div>
                )}
                {sources.length > 0 && (
                  <details className="text-xs text-ink-3">
                    <summary className="cursor-pointer">Hospital sources</summary>
                    <p className="mt-1">{sources.join(", ")}</p>
                  </details>
                )}
                <RecordCards message={msg} />
                {slots.length > 0 && (
                  <div className="flex max-w-[85%] flex-wrap gap-2 sm:max-w-[75%]">
                    {slots.map((slot) => (
                      <Button
                        key={`${slot.doctor_id}-${slot.scheduled_at}`}
                        variant="secondary"
                        size="sm"
                        label={slot.label}
                        isDisabled={working || voiceBusy}
                        onClick={() => void sendTyped(`Book the ${slot.label} slot`)}
                      />
                    ))}
                  </div>
                )}
                {msg.action_proposal && (
                  <ProposalCard
                    proposal={msg.action_proposal}
                    busy={busyProposalId === msg.action_proposal.id}
                    onConfirm={() => void handleConfirm(msg.action_proposal!.id)}
                    onReject={() => void handleReject(msg.action_proposal!.id)}
                  />
                )}
                <Text type="supporting" size="xsm">
                  {formatTime(msg.created_at)}
                </Text>
              </div>
            );
          })}

          {pendingUser && <UserBubble text={pendingUser} sending={showWorking} />}

          {showWorking && (
            <div role="status" className="flex items-center gap-2 text-sm text-slate-600">
              <Spinner size="sm" />
              <span>Working on it…</span>
            </div>
          )}
        </div>
      </div>

      <div className="border-t border-slate-200 bg-white px-4 py-3 sm:px-6">
        <div className="mx-auto flex max-w-3xl flex-col gap-2.5">
          <p role="status" aria-live="polite" className="sr-only">
            {announce}
          </p>
          {banner && (
            <Banner
              key={banner}
              status="error"
              title={banner}
              isDismissable
              onDismiss={() => {
                setError(null);
                voice.clearError();
              }}
            />
          )}
          {notice && !banner && (
            <Banner key={notice} status="info" title={notice} isDismissable onDismiss={() => setNotice(null)} />
          )}

          <form
            ref={composerRef}
            className="flex items-end gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              void sendTyped(input);
            }}
          >
            <div
              className="min-w-0 flex-1"
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                  e.preventDefault();
                  void sendTyped(input);
                }
              }}
            >
              <TextArea
                label="Message"
                isLabelHidden
                value={input}
                onChange={(value) => setInput(value)}
                placeholder="Type your message"
                rows={2}
                htmlMaxLength={2000}
                isDisabled={!conversation}
              />
            </div>
            <IconButton
              type="submit"
              variant="primary"
              size="lg"
              label="Send"
              icon={<SendHorizontal className="h-5 w-5" />}
              isDisabled={!input.trim() || working || !conversation}
            />
          </form>

          <VoiceControls
            state={voice.state}
            muted={voice.muted}
            userSpeaking={voice.userSpeaking}
            preparing={preparingVoice}
            disabled={!conversation || working}
            onTalk={() => void handleTalk()}
            onEnd={voice.stop}
            onToggleMute={voice.toggleMute}
          />
        </div>
      </div>

      <Dialog isOpen={consentOpen} onOpenChange={setConsentOpen} width={440}>
        <DialogHeader title="Talk with your assistant" onOpenChange={setConsentOpen} />
        <div className="flex flex-col gap-4 pt-2">
          <Text type="body">{consent?.notice}</Text>
          {consentError && <Banner status="error" title={consentError} />}
          <div className="flex flex-wrap justify-end gap-2">
            <Button variant="ghost" label="Not now" onClick={() => void answerConsent(false)} />
            <Button
              variant="primary"
              label="Allow voice"
              isLoading={consentBusy}
              onClick={() => void answerConsent(true)}
            />
          </div>
        </div>
      </Dialog>
    </div>
  );
}
