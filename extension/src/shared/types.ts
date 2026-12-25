/** What passes between the server, the background, the popup and the page. */
import type { Platform } from "./sites";

// --- From the server (server/app/schemas.py) --------------------------------

export interface Profile {
  contact: {
    first_name: string;
    last_name: string;
    phone: string;
    email: string;
    city: string;
    state: string;
    country: string;
  };
  batch_year: number | null;
  branch: string | null;
  semester: number | null;
  cpi: number | null;
  education: {
    institution: string;
    degree: string;
    field: string;
    start_year: number | null;
    end_year: number | null;
    score: string;
  }[];
  skills: string[];
  links: { linkedin: string; github: string; portfolio: string; other: string };
  answers: { question: string; answer: string }[];
}

export interface Resume {
  id: string;
  label: string;
  filename: string;
  content_type: string;
  size: number;
  is_default: boolean;
}

// --- Between the background and the page ------------------------------------

export type FieldKind =
  | "text"
  | "textarea"
  | "select"
  /** A list the page draws itself. Its options are unknown until it is opened. */
  | "combobox"
  | "radio"
  | "checkboxes"
  /** One box on its own: nearly always a consent or a declaration. */
  | "tick"
  | "file"
  /** A file question without a file input, as on Google Forms. */
  | "file-button";

/** Describes a question on the page. It never holds what the user typed. */
export interface Field {
  key: string;
  kind: FieldKind;
  label: string;
  /** Heading of the part of the form it is in. */
  section: string;
  inputType: string;
  name: string;
  id: string;
  autocomplete: string;
  accept: string;
  options: string[];
  required: boolean;
  /** "ours" was filled by an earlier click and has not been changed since. */
  state: "empty" | "ours" | "theirs";
}

export interface Scan {
  platform: Platform;
  fields: Field[];
  role: string;
  organisation: string;
  /** An earlier click attached a resume and the page still shows it. */
  attached: boolean;
}

export type Status = "filled" | "look" | "missing" | "optional" | "yours" | "kept";

/** What to do with one question. Only the values that are used reach the page. */
export interface Step {
  key: string;
  /** Several only for checkboxes. Absent when nothing is to be filled. */
  values?: string[];
  /** The outcome if all goes well. */
  status: Status;
  note: string;
}

export interface FilePayload {
  key: string;
  filename: string;
  contentType: string;
  base64: string;
}

export interface FieldResult {
  key: string;
  label: string;
  status: Status;
  note: string;
}

// --- Between the background and the popup -----------------------------------

export type ResumeOutcome = "attached" | "by-hand" | "no-field" | "none-chosen" | "already-there";

export interface FillResult {
  fields: FieldResult[];
  resume: ResumeOutcome;
  resumeId: string | null;
}

/** A form that was filled, until the user says whether they submitted it. */
export interface Pending {
  tabId: number;
  url: string;
  organisation: string;
  role: string;
  resumeId: string | null;
}

export type TabView =
  | {
      kind: "form";
      platform: Platform;
      organisation: string;
      role: string;
      url: string;
      /** This is the page shown after sending, so there is nothing left to fill. */
      sent: boolean;
    }
  /** `frames` are the origins that need the user's permission before they can be filled. */
  | {
      kind: "embedded";
      platform: Platform;
      organisation: string;
      role: string;
      url: string;
      frames: string[];
    }
  | { kind: "off" }
  | { kind: "unsupported" };

export interface State {
  server: string | null;
  /** The address typed before Chrome asked for permission, which can close the popup. */
  draftServer: string;
  emailHint: string;
  email: string | null;
  notice: string;
  tab: TabView;
  result: FillResult | null;
  pending: Pending | null;
}

export interface Requests {
  state: { in: { tabId: number }; out: State };
  draftServer: { in: { address: string }; out: null };
  setServer: { in: { address: string }; out: null };
  forgetServer: { in: object; out: null };
  signIn: { in: { email: string; password: string }; out: null };
  signOut: { in: object; out: null };
  resumes: { in: object; out: Resume[] };
  resumeFile: { in: { resumeId: string }; out: { filename: string; base64: string } };
  fill: { in: { tabId: number; resumeId: string | null }; out: FillResult };
  clear: { in: { tabId: number }; out: null };
  record: {
    in: { url: string; organisation: string; role: string; resumeId: string | null };
    out: null;
  };
  dismiss: { in: { url: string }; out: null };
}

export type RequestName = keyof Requests;
export type Reply<T> = { ok: true; value: T } | { ok: false; message: string; signedOut?: boolean };
