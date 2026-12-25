import { useState } from "react";
import { useNavigate } from "react-router";
import { keys, useChange } from "@/lib/api";
import { bridge } from "@/lib/bridge";
import type { AddApplication, ApplicationDetail, ApplicationKind } from "@/lib/types";
import { Dialog, SelectField, useToast } from "@/ui";
import { check, type Draft, edit, emptyDraft, toBody } from "./draft";
import { Fields } from "./Fields";
import { ChangeForm, fieldErrors } from "./shared";

export function AddDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  return (
    <Dialog open={open} wide title="Add an application" onClose={onClose}>
      <AddForm onClose={onClose} />
    </Dialog>
  );
}

function AddForm({ onClose }: { onClose: () => void }) {
  const toast = useToast();
  const navigate = useNavigate();
  const [draft, setDraft] = useState(emptyDraft);
  const [problems, setProblems] = useState<Record<string, string>>({});
  const add = useChange<AddApplication, ApplicationDetail>(
    (body) => bridge.request("POST", "/applications", { body }),
    [keys.applications],
  );
  const change = (part: Partial<Draft>) => setDraft((now) => edit(now, part));

  function submit() {
    const found = check(draft);
    setProblems(found);
    if (Object.keys(found).length) return;
    add.mutate(toBody(draft), {
      onSuccess: (added) => {
        toast("Application added");
        onClose();
        void navigate(`/applications/${added.id}`);
      },
    });
  }

  return (
    <ChangeForm
      onSubmit={submit}
      onCancel={onClose}
      submitLabel="Add application"
      busy={add.isPending}
      error={add.error}
    >
      <p className="text-muted">
        For anything not in the openings list. An opening on LinkedIn works too: paste its link and
        type the details.
      </p>
      <SelectField
        label="Kind"
        value={draft.kind}
        onChange={(changed) => change({ kind: changed.target.value as ApplicationKind })}
        options={[
          { value: "job", label: "Internship, job, research or fellowship" },
          { value: "event", label: "Hackathon or competition" },
        ]}
      />
      <Fields draft={draft} onChange={change} errors={{ ...fieldErrors(add.error), ...problems }} />
    </ChangeForm>
  );
}
