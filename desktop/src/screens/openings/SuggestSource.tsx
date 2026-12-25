import { useState } from "react";
import { useChange } from "@/lib/api";
import { bridge } from "@/lib/bridge";
import type { Suggestion } from "@/lib/types";
import { Dialog, TextArea, TextField, useToast } from "@/ui";
import { ChangeForm, fieldErrors } from "../applications/shared";

export function SuggestSource({ open, onClose }: { open: boolean; onClose: () => void }) {
  return (
    <Dialog open={open} title="Suggest a source" onClose={onClose}>
      <SuggestForm onClose={onClose} />
    </Dialog>
  );
}

function SuggestForm({ onClose }: { onClose: () => void }) {
  const toast = useToast();
  const [name, setName] = useState("");
  const [url, setUrl] = useState("");
  const [note, setNote] = useState("");
  const [problems, setProblems] = useState<Record<string, string>>({});
  const send = useChange<{ name: string; url: string; note: string }, Suggestion>(
    (body) => bridge.request("POST", "/source-suggestions", { body }),
    [],
  );
  const errors = { ...fieldErrors(send.error), ...problems };

  function submit() {
    const found: Record<string, string> = {};
    if (!name.trim()) found.name = "Enter a name";
    if (!/^https?:\/\/\S+$/i.test(url.trim()))
      found.url = "Enter a full web address, starting with https://";
    setProblems(found);
    if (Object.keys(found).length) return;
    send.mutate(
      { name: name.trim(), url: url.trim(), note: note.trim() },
      {
        onSuccess: () => {
          toast("Suggestion sent to the admins");
          onClose();
        },
      },
    );
  }

  return (
    <ChangeForm
      onSubmit={submit}
      onCancel={onClose}
      submitLabel="Send suggestion"
      busy={send.isPending}
      error={send.error}
    >
      <p className="text-muted">
        Know a page that lists internships, jobs or hackathons? An admin checks its rules before
        adding it.
      </p>
      <TextField
        label="Name"
        value={name}
        maxLength={200}
        onChange={(event) => setName(event.target.value)}
        error={errors.name}
      />
      <TextField
        label="Web address"
        type="url"
        placeholder="https://"
        value={url}
        maxLength={2000}
        onChange={(event) => setUrl(event.target.value)}
        error={errors.url}
      />
      <TextArea
        label="Note (optional)"
        value={note}
        maxLength={5000}
        onChange={(event) => setNote(event.target.value)}
        error={errors.note}
      />
    </ChangeForm>
  );
}
