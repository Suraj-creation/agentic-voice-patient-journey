import { Copy, TriangleAlert } from "lucide-react";
import { useState } from "react";

import { Modal } from "@/components/common/Modal";
import { Button } from "@/components/ui/button";

/**
 * Shows a temporary password exactly once. The parent keeps it only in state while this is open
 * and clears it on close, so it cannot be shown again.
 */
export function TemporaryPasswordDialog({
  email,
  password,
  onClose,
}: {
  email: string | null;
  password: string | null;
  onClose: () => void;
}) {
  const [copied, setCopied] = useState(false);
  const [copyFailed, setCopyFailed] = useState(false);

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(password ?? "");
      setCopied(true);
      setCopyFailed(false);
    } catch {
      setCopyFailed(true);
    }
  };

  return (
    <Modal
      open={password !== null}
      onClose={onClose}
      title="Temporary password"
      description={email ? `Account created for ${email}.` : undefined}
      size="sm"
      footer={<Button onClick={onClose}>I have saved it</Button>}
    >
      <div className="space-y-3">
        <div role="alert" className="flex items-start gap-2.5 rounded-lg border border-warning-line bg-warning-soft px-3.5 py-3 text-sm text-warning-ink">
          <TriangleAlert className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          <span>This password is shown only once. Copy it now and hand it to the staff member. It cannot be retrieved later.</span>
        </div>
        <div className="flex items-center gap-2">
          <code aria-label="Temporary password" className="min-w-0 flex-1 select-all break-all rounded-md border border-line bg-surface-2 px-3 py-2 font-mono text-sm text-ink">
            {password}
          </code>
          <Button variant="outline" onClick={() => void copy()} className="gap-1.5">
            <Copy className="h-4 w-4" aria-hidden="true" />
            {copied ? "Copied" : "Copy"}
          </Button>
        </div>
        {copyFailed && <p className="text-caption text-danger-ink">Copy failed. Select the password and copy it manually.</p>}
      </div>
    </Modal>
  );
}
