import { useState } from "react";
import { useChange } from "@/lib/api";
import { bridge } from "@/lib/bridge";
import type { Application } from "@/lib/types";
import { Button, Dialog, TextField } from "@/ui";
import { ChangeForm, fieldErrors } from "./shared";

export function EmailDraft({
  application,
  open,
  onClose,
}: {
  application: Application;
  open: boolean;
  onClose: () => void;
}) {
  return (
    <Dialog open={open} title="Prepare an email" onClose={onClose}>
      <DraftForm application={application} onClose={onClose} />
    </Dialog>
  );
}

function DraftForm({ application, onClose }: { application: Application; onClose: () => void }) {
  const [to, setTo] = useState("");
  const [problem, setProblem] = useState("");
  const draft = useChange<string, void>(
    (address) =>
      bridge.openFile(`/applications/${application.id}/email-draft`, "application-email.eml", {
        to: address,
      }),
    [],
  );

  function submit() {
    const address = to.trim();
    if (!/^\S+@\S+\.\S+$/.test(address)) return setProblem("Enter a full email address");
    setProblem("");
    draft.mutate(address);
  }

  if (draft.isSuccess)
    return (
      <div className="flex flex-col gap-6">
        <p role="status">
          The draft is open in your email app. Check it, write your message and send it from there.
          Nothing has been sent yet.
        </p>
        <div className="flex justify-end">
          <Button kind="primary" onClick={onClose}>
            Done
          </Button>
        </div>
      </div>
    );

  return (
    <ChangeForm
      onSubmit={submit}
      onCancel={onClose}
      submitLabel="Open draft"
      busy={draft.isPending}
      error={draft.error}
    >
      <p>
        {application.resume_id
          ? `This opens a draft in your email app with your resume “${application.resume_label ?? "chosen here"}” attached. You check it and send it.`
          : "This opens a draft in your email app. No resume is chosen for this application, so choose one and save it first if you want it attached."}
      </p>
      <TextField
        label="Send to"
        type="email"
        placeholder="careers@company.example"
        value={to}
        onChange={(event) => setTo(event.target.value)}
        error={problem || fieldErrors(draft.error).to}
      />
    </ChangeForm>
  );
}
