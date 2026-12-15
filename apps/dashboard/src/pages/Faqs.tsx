import { useState } from "react";
import type { FormEvent } from "react";
import { fieldError, useAction, useLoad } from "../hooks";
import { useAuthed } from "../auth/session";
import type { Faq, Language } from "../api/types";
import {
  Badge,
  Button,
  CheckField,
  ConfirmDialog,
  Dialog,
  Empty,
  ErrorNotice,
  Loading,
  PageHeader,
  TextAreaField,
  TextField,
} from "../components/ui";

const LANGUAGES: { code: Language; label: string }[] = [
  { code: "en", label: "English" },
  { code: "sw", label: "Kiswahili" },
];

function FaqDialog({ faq, language, onClose, onSaved }: {
  faq?: Faq; language: Language; onClose(): void; onSaved(): void;
}) {
  const { api } = useAuthed();
  const action = useAction();
  const [question, setQuestion] = useState(faq?.question ?? "");
  const [answer, setAnswer] = useState(faq?.answer ?? "");
  const [active, setActive] = useState(faq?.active ?? true);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const body = { language: faq?.language ?? language, question: question.trim(), answer: answer.trim(), active };
    const saved = await action.run(() => (faq ? api.business.updateFaq(faq.id, body) : api.business.createFaq(body)));
    if (saved) {
      onSaved();
      onClose();
    }
  };

  return (
    <Dialog title={faq ? "Edit question" : "Add a question"} onClose={onClose}>
      <form className="form" onSubmit={(e) => void submit(e)} noValidate>
        <ErrorNotice error={action.error} />
        <TextField label="Customer question" value={question} required maxLength={500}
          onChange={(e) => setQuestion(e.target.value)} error={fieldError(action.error, "question")} />
        <TextAreaField label="Answer" value={answer} required maxLength={2000} rows={5}
          hint="Write the answer exactly as the assistant should say it. Do not include prices or stock; those come from your catalogue."
          onChange={(e) => setAnswer(e.target.value)} error={fieldError(action.error, "answer")} />
        <CheckField label="Active" checked={active} onChange={(e) => setActive(e.target.checked)} />
        <div className="row">
          <Button type="submit" busy={action.pending}>{faq ? "Save changes" : "Add question"}</Button>
          <Button variant="link" onClick={onClose}>Cancel</Button>
        </div>
      </form>
    </Dialog>
  );
}

export function FaqsPage() {
  const { api, can } = useAuthed();
  const [language, setLanguage] = useState<Language>("en");
  const load = useLoad(() => api.business.faqs(language), [api, language]);
  const remove = useAction();
  const [editing, setEditing] = useState<Faq | "new" | null>(null);
  const [deleting, setDeleting] = useState<Faq | null>(null);

  const confirmDelete = async () => {
    if (!deleting) return;
    const done = await remove.run(async () => {
      await api.business.deleteFaq(deleting.id);
      return true;
    });
    if (done) {
      setDeleting(null);
      load.reload();
    }
  };

  return (
    <>
      <PageHeader
        title="Assistant FAQs"
        intro="Approved answers your WhatsApp assistant can give to common questions."
        actions={can.writeFaqs ? <Button onClick={() => setEditing("new")}>Add question</Button> : null}
      />
      <div role="tablist" aria-label="Language" className="tabs">
        {LANGUAGES.map((l) => (
          <button key={l.code} type="button" role="tab" aria-selected={language === l.code}
            className={language === l.code ? "tab active" : "tab"} onClick={() => setLanguage(l.code)}>
            {l.label}
          </button>
        ))}
      </div>
      <ErrorNotice error={load.error} />
      {load.loading && !load.data ? <Loading /> : null}
      {load.data && load.data.length === 0 ? (
        <Empty title={`No ${language === "en" ? "English" : "Kiswahili"} questions yet`}>
          {can.writeFaqs ? "Add the questions customers ask most, such as delivery, returns and opening hours." : null}
        </Empty>
      ) : null}
      {load.data && load.data.length > 0 ? (
        <ul className="list">
          {load.data.map((faq) => (
            <li key={faq.id} className="list-item list-item-top">
              <div>
                <strong>{faq.question}</strong>
                <p className="pre">{faq.answer}</p>
              </div>
              <div className="item-side">
                {faq.active ? <Badge tone="good">Active</Badge> : <Badge tone="off">Inactive</Badge>}
                {can.writeFaqs ? (
                  <div className="row">
                    <Button variant="secondary" onClick={() => setEditing(faq)}>Edit</Button>
                    <Button variant="danger" onClick={() => setDeleting(faq)}>Delete</Button>
                  </div>
                ) : null}
              </div>
            </li>
          ))}
        </ul>
      ) : null}
      {editing ? (
        <FaqDialog faq={editing === "new" ? undefined : editing} language={language} onClose={() => setEditing(null)}
          onSaved={() => load.reload()} />
      ) : null}
      {deleting ? (
        <ConfirmDialog title="Delete question" confirmLabel="Delete" busy={remove.pending} error={remove.error}
          message={`Delete “${deleting.question}”? The assistant will stop answering it.`}
          onClose={() => { remove.clearError(); setDeleting(null); }} onConfirm={() => void confirmDelete()} />
      ) : null}
    </>
  );
}
