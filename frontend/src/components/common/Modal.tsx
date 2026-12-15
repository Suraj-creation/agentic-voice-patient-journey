import { X } from "lucide-react";
import React, { useEffect, useRef } from "react";

import { ErrorAlert } from "@/components/common/FeedbackStates";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

/**
 * Native <dialog> modal: focus trap, Escape and inert background come from the platform.
 * `side="right"` docks it as a drawer (full width on phones). Children mount only while open,
 * so forms reset every time.
 */
export function Modal({
  open,
  onClose,
  title,
  description,
  side = "center",
  size = "md",
  children,
  footer,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  description?: string;
  side?: "center" | "right";
  size?: "sm" | "md" | "lg";
  children: React.ReactNode;
  footer?: React.ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    if (open && !el.open) el.showModal();
    if (!open && el.open) el.close();
  }, [open]);

  const width = size === "sm" ? "max-w-md" : size === "lg" ? "max-w-3xl" : "max-w-xl";
  const titleId = `modal-title-${title.replace(/\W+/g, "-").toLowerCase()}`;

  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      onClick={(e) => {
        if (e.target === ref.current) onClose();
      }}
      className={cn(
        "m-auto w-[calc(100%-1.5rem)] rounded-xl border border-line bg-surface p-0 text-ink shadow-e3 backdrop:bg-ink/40",
        side === "right"
          ? "!m-0 !ml-auto h-dvh max-h-dvh w-full max-w-xl rounded-none sm:rounded-l-xl"
          : width,
        !open && "hidden"
      )}
    >
      {open && (
        <div className="flex max-h-[90dvh] flex-col" style={side === "right" ? { height: "100dvh", maxHeight: "100dvh" } : undefined}>
          <div className="flex items-start justify-between gap-3 border-b border-line px-5 py-4">
            <div className="min-w-0">
              <h2 id={titleId} className="text-heading text-ink">
                {title}
              </h2>
              {description && <p className="mt-0.5 text-sm text-ink-3">{description}</p>}
            </div>
            <button
              type="button"
              onClick={onClose}
              aria-label="Close"
              className="-mr-1.5 flex h-9 w-9 shrink-0 cursor-pointer items-center justify-center rounded-md text-ink-3 hover:bg-brand-50 hover:text-ink"
            >
              <X className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>
          <div className="min-h-0 flex-1 overflow-y-auto px-5 py-4">{children}</div>
          {footer && <div className="flex flex-wrap justify-end gap-2 border-t border-line px-5 py-3">{footer}</div>}
        </div>
      )}
    </dialog>
  );
}

/** Yes/no confirmation built on Modal. The confirm button keeps the action's name. */
export function ConfirmDialog({
  open,
  title,
  description,
  confirmLabel,
  cancelLabel = "Keep as is",
  destructive = false,
  busy = false,
  error,
  onConfirm,
  onClose,
  children,
}: {
  open: boolean;
  title: string;
  description?: string;
  confirmLabel: string;
  cancelLabel?: string;
  destructive?: boolean;
  busy?: boolean;
  error?: string | null;
  onConfirm: () => void;
  onClose: () => void;
  children?: React.ReactNode;
}) {
  return (
    <Modal
      open={open}
      onClose={onClose}
      title={title}
      description={description}
      size="sm"
      footer={
        <>
          <Button variant="outline" onClick={onClose} disabled={busy}>
            {cancelLabel}
          </Button>
          <Button variant={destructive ? "destructive" : "default"} onClick={onConfirm} disabled={busy}>
            {busy ? "Working..." : confirmLabel}
          </Button>
        </>
      }
    >
      <div className="space-y-3">
        {children}
        <ErrorAlert message={error ?? null} />
      </div>
    </Modal>
  );
}
