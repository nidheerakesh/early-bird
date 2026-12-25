/** The form for one application: text while typing, and what is sent to the server. */
import { today } from "@/lib/format";
import type {
  AddApplication,
  Application,
  ApplicationKind,
  ApplicationStatus,
  UpdateApplication,
} from "@/lib/types";
import { sentStatus, statusesFor } from "./shared";

/** Every value is text here. "" means nothing entered. */
export interface Draft {
  kind: ApplicationKind;
  organisation: string;
  role: string;
  link: string;
  status: ApplicationStatus;
  applied_on: string;
  resume_id: string;
  deadline: string;
  notes: string;
}

export const emptyDraft: Draft = {
  kind: "job",
  organisation: "",
  role: "",
  link: "",
  status: "saved",
  applied_on: "",
  resume_id: "",
  deadline: "",
  notes: "",
};

export const toDraft = (application: Application): Draft => ({
  kind: application.kind,
  organisation: application.organisation,
  role: application.role,
  link: application.link,
  status: application.status,
  applied_on: application.applied_on ?? "",
  resume_id: application.resume_id ?? "",
  deadline: application.deadline ?? "",
  notes: application.notes,
});

/** Applies one edit, and keeps the fields that depend on it sensible. */
export function edit(draft: Draft, part: Partial<Draft>): Draft {
  const next = { ...draft, ...part };
  if (!statusesFor(next.kind).includes(next.status)) next.status = "saved";
  // The date is on screen and can be changed, so filling in today is an offer, not a record.
  if (part.status === sentStatus(next.kind) && draft.status === "saved" && !next.applied_on)
    next.applied_on = today();
  return next;
}

/** `stored` is what is being edited. An event that came without an organiser may stay that way. */
export function check(draft: Draft, stored?: Draft): Record<string, string> {
  const problems: Record<string, string> = {};
  const event = draft.kind === "event";
  if (!draft.organisation.trim() && stored?.organisation !== "")
    problems.organisation = event ? "Enter the organiser" : "Enter the organisation";
  if (!draft.role.trim()) problems.role = event ? "Enter the event's name" : "Enter the role";
  if (draft.link.trim() && !/^https?:\/\/\S+$/i.test(draft.link.trim()))
    problems.link = "Enter a full web address, starting with https://";
  if (draft.applied_on > today()) problems.applied_on = "This date is in the future";
  return problems;
}

export const toBody = (draft: Draft): AddApplication => ({
  kind: draft.kind,
  organisation: draft.organisation.trim(),
  role: draft.role.trim(),
  link: draft.link.trim() || null,
  status: draft.status,
  applied_on: draft.applied_on || null,
  resume_id: draft.resume_id || null,
  deadline: draft.deadline || null,
  notes: draft.notes,
});

export type Changes = Partial<UpdateApplication>;

/** Only what differs, so a change made elsewhere to another field is not undone. */
export function changes(from: Draft, to: Draft): Changes {
  const before = toBody(from);
  const { kind: _, ...after } = toBody(to);
  return Object.fromEntries(
    Object.entries(after).filter(([name, value]) => value !== before[name as keyof typeof before]),
  );
}
