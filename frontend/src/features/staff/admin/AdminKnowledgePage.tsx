import { FilePlus2, FileText } from "lucide-react";
import { useEffect, useState } from "react";

import { api } from "@/api/client";
import { EmptyState, ErrorAlert, ListSkeleton, SuccessAlert } from "@/components/common/FeedbackStates";
import { Field } from "@/components/common/Field";
import { ConfirmDialog, Modal } from "@/components/common/Modal";
import { PageHeader } from "@/components/common/PageHeader";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { MarkdownPreview } from "@/features/staff/admin/MarkdownPreview";
import { humanize } from "@/lib/format";
import { formatHospitalDateTimeShort } from "@/lib/hospitalTime";
import { errorText, useLoad } from "@/lib/useLoad";
import { cn } from "@/lib/utils";

const TOPIC_RE = /^[a-z][a-z0-9_]{1,63}$/;
const FILE_RE = /^[A-Za-z0-9][A-Za-z0-9_-]{0,95}\.md$/;

interface Sel {
  topic: string;
  filename: string;
}

function Editor({ sel, onSaved, onDeleted }: { sel: Sel; onSaved: () => void; onDeleted: () => void }) {
  const doc = useLoad(() => api.admin.knowledge.get(sel.topic, sel.filename), [sel.topic, sel.filename], "Could not open this document.");
  const [text, setText] = useState("");
  const [original, setOriginal] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [view, setView] = useState<"edit" | "preview">("edit");

  useEffect(() => {
    if (doc.data) {
      setText(doc.data.markdown);
      setOriginal(doc.data.markdown);
      setSaved(false);
    }
  }, [doc.data]);

  const dirty = text !== original;

  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      const res = await api.admin.knowledge.save(sel.topic, sel.filename, text);
      setOriginal(res.markdown);
      setText(res.markdown);
      setSaved(true);
      onSaved();
    } catch (err) {
      setError(errorText(err, "Could not save the document."));
    } finally {
      setBusy(false);
    }
  };

  const remove = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.admin.knowledge.remove(sel.topic, sel.filename);
      onDeleted();
    } catch (err) {
      setConfirmDelete(false);
      setError(errorText(err, "Could not delete the document."));
    } finally {
      setBusy(false);
    }
  };

  if (doc.loading && !doc.data) return <ListSkeleton rows={3} label="Opening document" />;

  return (
    <section aria-label="Document editor" className="space-y-3 rounded-xl border border-line bg-surface p-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <h2 className="truncate text-heading text-ink">{doc.data?.title ?? sel.filename}</h2>
          <p className="text-caption text-ink-3">
            {humanize(sel.topic)} / {sel.filename}
            {doc.data ? ` · updated ${formatHospitalDateTimeShort(doc.data.updated_at)}` : ""}
          </p>
        </div>
        {dirty && <span className="rounded-full bg-warning-soft px-2.5 py-0.5 text-caption font-semibold text-warning-ink">Unsaved changes</span>}
      </div>
      <ErrorAlert message={doc.error ?? error} />
      {saved && !dirty && <SuccessAlert message="Saved and re-indexed. The assistant uses the new text now." />}
      <div role="tablist" aria-label="Editor view" className="flex gap-1 border-b border-line">
        {(["edit", "preview"] as const).map((v) => (
          <button key={v} role="tab" type="button" aria-selected={view === v} onClick={() => setView(v)} className={cn("-mb-px h-9 cursor-pointer border-b-2 px-3 text-sm font-semibold capitalize", view === v ? "border-brand-700 text-brand-800" : "border-transparent text-ink-3 hover:text-ink")}>
            {v}
          </button>
        ))}
      </div>
      {view === "edit" ? (
        <>
          <label htmlFor="kb-text" className="sr-only">
            Markdown
          </label>
          <textarea
            id="kb-text"
            value={text}
            onChange={(e) => setText(e.target.value)}
            spellCheck
            className="min-h-[22rem] w-full resize-y rounded-md border border-input bg-surface p-3 font-mono text-sm text-ink focus-visible:border-brand-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/30"
          />
        </>
      ) : (
        <div className="min-h-[22rem] rounded-md border border-line bg-surface-2 p-4">
          <MarkdownPreview source={text} />
        </div>
      )}
      <div className="flex flex-wrap justify-between gap-2">
        <Button variant="ghost" className="text-danger-ink" onClick={() => setConfirmDelete(true)} disabled={busy}>
          Delete document
        </Button>
        <div className="flex gap-2">
          <Button variant="outline" onClick={() => setText(original)} disabled={!dirty || busy}>
            Discard changes
          </Button>
          <Button onClick={() => void save()} disabled={!dirty || busy || !text.trim()}>
            Save and re-index
          </Button>
        </div>
      </div>
      <ConfirmDialog
        open={confirmDelete}
        title="Delete this document?"
        description={`${sel.topic}/${sel.filename} and its search index entries are removed. The assistant stops using it.`}
        confirmLabel="Delete document"
        destructive
        busy={busy}
        onConfirm={() => void remove()}
        onClose={() => setConfirmDelete(false)}
      />
    </section>
  );
}

function NewDocForm({ topics, onCreated, onClose }: { topics: string[]; onCreated: (s: Sel) => void; onClose: () => void }) {
  const [topic, setTopic] = useState(topics[0] ?? "");
  const [filename, setFilename] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const t = topic.trim();
    const f = filename.trim().endsWith(".md") ? filename.trim() : `${filename.trim()}.md`;
    if (!TOPIC_RE.test(t)) return setError("Topic must be lowercase letters, digits and underscores, starting with a letter (2 to 64 characters).");
    if (!FILE_RE.test(f)) return setError("File name may use letters, digits, - and _ only, and ends in .md.");
    setBusy(true);
    setError(null);
    try {
      await api.admin.knowledge.save(t, f, `# ${humanize(f.replace(/\.md$/, ""))}\n\n`);
      onCreated({ topic: t, filename: f });
    } catch (err) {
      setError(errorText(err, "Could not create the document."));
    } finally {
      setBusy(false);
    }
  };

  return (
    <form onSubmit={submit} className="space-y-4">
      <Field id="kb-topic" label="Topic" required hint="Pick an existing topic or type a new lowercase one, for example billing_faq.">
        <Input list="kb-topics" value={topic} onChange={(e) => setTopic(e.target.value)} required />
      </Field>
      <datalist id="kb-topics">
        {topics.map((t) => (
          <option key={t} value={t} />
        ))}
      </datalist>
      <Field id="kb-file" label="File name" required hint="For example visiting_hours.md">
        <Input value={filename} onChange={(e) => setFilename(e.target.value)} required />
      </Field>
      <ErrorAlert message={error} />
      <div className="flex justify-end gap-2">
        <Button variant="outline" onClick={onClose} disabled={busy}>
          Cancel
        </Button>
        <Button type="submit" disabled={busy}>
          Create document
        </Button>
      </div>
    </form>
  );
}

export function AdminKnowledgePage() {
  const topics = useLoad(() => api.admin.knowledge.topics(), [], "Could not load the knowledge base.");
  const [sel, setSel] = useState<Sel | null>(null);
  const [newOpen, setNewOpen] = useState(false);

  return (
    <div className="space-y-5">
      <PageHeader
        title="Knowledge base"
        description="Hospital information the assistant answers from. Saving a document re-indexes it immediately."
        actions={
          <Button className="gap-1.5" onClick={() => setNewOpen(true)}>
            <FilePlus2 className="h-4 w-4" aria-hidden="true" />
            New document
          </Button>
        }
      />
      <ErrorAlert message={topics.error} />
      {topics.loading && !topics.data ? (
        <ListSkeleton rows={4} label="Loading topics" />
      ) : (topics.data ?? []).length === 0 && !topics.error ? (
        <EmptyState icon={FileText} title="No documents yet" description="Create the first document." />
      ) : (
        <div className="grid grid-cols-[minmax(0,1fr)] gap-4 lg:grid-cols-[18rem_minmax(0,1fr)]">
          <nav aria-label="Knowledge topics" className="space-y-4">
            {(topics.data ?? []).map((t) => (
              <div key={t.topic}>
                <h2 className="mb-1 px-1 text-caption font-semibold uppercase tracking-wide text-ink-3">{t.title}</h2>
                <ul className="space-y-1">
                  {t.documents.map((d) => {
                    const active = sel?.topic === t.topic && sel.filename === d.filename;
                    return (
                      <li key={d.filename}>
                        <button
                          type="button"
                          aria-current={active ? "true" : undefined}
                          onClick={() => setSel({ topic: t.topic, filename: d.filename })}
                          className={cn("w-full cursor-pointer rounded-lg border px-3 py-2 text-left text-sm transition-colors hover:bg-brand-50", active ? "border-brand-600 bg-brand-50" : "border-line bg-surface")}
                        >
                          <span className="block truncate font-medium text-ink">{d.title}</span>
                          <span className="block truncate text-caption text-ink-3">{d.filename} · {d.chars.toLocaleString("en-IN")} chars</span>
                        </button>
                      </li>
                    );
                  })}
                  {t.documents.length === 0 && <li className="px-1 text-sm text-ink-3">No documents</li>}
                </ul>
              </div>
            ))}
          </nav>
          {sel ? (
            <Editor
              key={`${sel.topic}/${sel.filename}`}
              sel={sel}
              onSaved={() => void topics.reload()}
              onDeleted={() => {
                setSel(null);
                void topics.reload();
              }}
            />
          ) : (
            <EmptyState title="Select a document" description="Choose a document on the left to edit it, or create a new one." />
          )}
        </div>
      )}
      <Modal open={newOpen} onClose={() => setNewOpen(false)} title="New document" size="sm">
        <NewDocForm
          topics={(topics.data ?? []).map((t) => t.topic)}
          onClose={() => setNewOpen(false)}
          onCreated={(s) => {
            setNewOpen(false);
            setSel(s);
            void topics.reload();
          }}
        />
      </Modal>
    </div>
  );
}
