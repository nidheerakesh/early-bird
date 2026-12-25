import { useState } from "react";
import { today } from "@/lib/format";
import type { ApplicationKind } from "@/lib/types";
import { TextField } from "@/ui";
import { ChangeForm, fieldErrors, ResumeField, useResumes } from "./shared";

/** Asks for the date and the resume when something moves to "Applied" or "Registered". */
export function AppliedForm({
  kind,
  current,
  busy,
  error,
  onSubmit,
  onCancel,
}: {
  kind: ApplicationKind;
  current?: { id: string | null; label: string | null };
  busy: boolean;
  error: Error | null;
  onSubmit: (sent: { applied_on: string; resume_id: string | null }) => void;
  onCancel: () => void;
}) {
  const event = kind === "event";
  const resumes = useResumes();
  const [day, setDay] = useState(today());
  const [picked, setPicked] = useState<string | null>(null);
  const [dayError, setDayError] = useState("");
  const usual = event ? "" : (resumes.data?.find((resume) => resume.is_default)?.id ?? "");
  const resume = picked ?? current?.id ?? usual;

  function submit() {
    if (!day) return setDayError("Enter the date");
    if (day > today()) return setDayError("This date is in the future");
    setDayError("");
    onSubmit({ applied_on: day, resume_id: resume || null });
  }

  return (
    <ChangeForm
      onSubmit={submit}
      onCancel={onCancel}
      submitLabel={event ? "Mark as registered" : "Mark as applied"}
      busy={busy}
      disabled={resumes.isLoading}
      error={error}
    >
      <TextField
        label={event ? "Date you registered" : "Date you applied"}
        type="date"
        max={today()}
        value={day}
        onChange={(changed) => setDay(changed.target.value)}
        error={dayError || fieldErrors(error).applied_on}
      />
      <ResumeField
        value={resume}
        onChange={setPicked}
        current={current}
        error={fieldErrors(error).resume_id}
      />
    </ChangeForm>
  );
}
