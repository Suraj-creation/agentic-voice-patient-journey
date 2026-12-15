import { Button } from "@astryxdesign/core/Button";
import { IconButton } from "@astryxdesign/core/IconButton";
import { Spinner } from "@astryxdesign/core/Spinner";
import { Mic, MicOff, PhoneOff } from "lucide-react";
import { useEffect, useRef } from "react";

import type { VoiceState } from "./useRealtimeVoice";

function statusText(state: VoiceState, muted: boolean, userSpeaking: boolean): string {
  if (state === "connecting") return "Connecting";
  if (state === "processing") return "Working on it";
  if (state === "speaking") return "Speaking";
  if (muted) return "Microphone is muted";
  return userSpeaking ? "Hearing you" : "Listening";
}

export function VoiceControls({
  state,
  muted,
  userSpeaking,
  preparing,
  disabled,
  onTalk,
  onEnd,
  onToggleMute,
}: {
  state: VoiceState;
  muted: boolean;
  userSpeaking: boolean;
  preparing: boolean;
  disabled: boolean;
  onTalk: () => void;
  onEnd: () => void;
  onToggleMute: () => void;
}) {
  const live = state !== "idle" && state !== "connecting";
  const endRef = useRef<HTMLButtonElement>(null);
  // The Talk button disappears when the call starts; keep keyboard focus on the call controls.
  useEffect(() => {
    if (live) endRef.current?.focus();
  }, [live]);
  const text = statusText(state, muted, userSpeaking);

  return (
    <div>
      <p role="status" aria-live="polite" className="sr-only">
        {state === "idle" ? "" : `Voice: ${text}`}
      </p>
      {!live ? (
        <Button
          variant="primary"
          size="lg"
          width="100%"
          label={state === "connecting" || preparing ? "Connecting" : "Talk"}
          icon={<Mic className="h-5 w-5" aria-hidden="true" />}
          isLoading={state === "connecting" || preparing}
          isDisabled={disabled}
          onClick={onTalk}
        />
      ) : (
        <div
          role="group"
          aria-label="Voice conversation"
          className="flex items-center gap-3 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2"
        >
          <span
            className="voice-orb"
            data-state={muted && state === "listening" ? "muted" : state}
            data-speaking-user={userSpeaking ? "true" : "false"}
            aria-hidden="true"
          >
            {state === "processing" ? (
              <Spinner size="sm" shade="inherit" />
            ) : state === "speaking" ? (
              <span className="voice-bars">
                <i />
                <i />
                <i />
                <i />
              </span>
            ) : muted ? (
              <MicOff className="h-5 w-5" />
            ) : (
              <Mic className="h-5 w-5" />
            )}
          </span>
          <span className="min-w-0 flex-1 truncate text-sm font-medium text-slate-900">{text}</span>
          <IconButton
            variant="secondary"
            label={muted ? "Unmute microphone" : "Mute microphone"}
            aria-pressed={muted}
            icon={muted ? <MicOff className="h-4 w-4" /> : <Mic className="h-4 w-4" />}
            onClick={onToggleMute}
          />
          <Button
            ref={endRef}
            variant="destructive"
            label="End"
            icon={<PhoneOff className="h-4 w-4" aria-hidden="true" />}
            onClick={onEnd}
          />
        </div>
      )}
    </div>
  );
}
