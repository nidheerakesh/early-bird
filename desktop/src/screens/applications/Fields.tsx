import { STATUS_LABELS } from "@/lib/format";
import type { ApplicationStatus } from "@/lib/types";
import { SelectField, TextArea, TextField } from "@/ui";
import type { Draft } from "./draft";
import { ResumeField, statusesFor } from "./shared";

/** The fields shared by adding and editing. */
export function Fields({
  draft,
  onChange,
  errors,
  currentResume,
  children,
}: {
  draft: Draft;
  onChange: (part: Partial<Draft>) => void;
  errors: Record<string, string>;
  currentResume?: { id: string | null; label: string | null };
  /** Shown right after the status. */
  children?: React.ReactNode;
}) {
  const event = draft.kind === "event";
  return (
    <div className="@container">
      <div className="grid gap-4 @md:grid-cols-2">
        <TextField
          label={event ? "Event" : "Role"}
          value={draft.role}
          maxLength={200}
          onChange={(changed) => onChange({ role: changed.target.value })}
          error={errors.role}
        />
        <TextField
          label={event ? "Organiser" : "Organisation"}
          value={draft.organisation}
          maxLength={200}
          onChange={(changed) => onChange({ organisation: changed.target.value })}
          error={errors.organisation}
        />
        <SelectField
          label="Status"
          value={draft.status}
          onChange={(changed) => onChange({ status: changed.target.value as ApplicationStatus })}
          options={statusesFor(draft.kind).map((status) => ({
            value: status,
            label: STATUS_LABELS[status],
          }))}
          error={errors.status}
        />
        <TextField
          label={event ? "Date you registered" : "Date you applied"}
          type="date"
          value={draft.applied_on}
          onChange={(changed) => onChange({ applied_on: changed.target.value })}
          error={errors.applied_on}
        />
        {children && <div className="@md:col-span-2">{children}</div>}
        <TextField
          label="Deadline"
          type="date"
          value={draft.deadline}
          onChange={(changed) => onChange({ deadline: changed.target.value })}
          error={errors.deadline}
        />
        <ResumeField
          value={draft.resume_id}
          onChange={(id) => onChange({ resume_id: id })}
          current={currentResume}
          error={errors.resume_id}
        />
        <div className="@md:col-span-2">
          <TextField
            label="Link"
            type="url"
            placeholder="https://"
            value={draft.link}
            maxLength={2000}
            onChange={(changed) => onChange({ link: changed.target.value })}
            error={errors.link}
          />
        </div>
        <div className="@md:col-span-2">
          <TextArea
            label="Notes"
            value={draft.notes}
            maxLength={5000}
            onChange={(changed) => onChange({ notes: changed.target.value })}
            error={errors.notes}
          />
        </div>
      </div>
    </div>
  );
}
