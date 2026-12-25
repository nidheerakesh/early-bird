/** The profile as it is typed, and how that turns into what the server keeps. */
import type { ProfileData } from "@/lib/types";

type Full<T> = { [K in keyof T]-?: T[K] };
type EducationForm = {
  institution: string;
  degree: string;
  field: string;
  start_year: string;
  end_year: string;
  score: string;
};
type ProjectForm = { title: string; description: string; link: string };
type AnswerForm = { question: string; answer: string };

/** Numbers stay as typed text, so a half-typed "8." is never lost. */
export interface ProfileForm {
  batch_year: string;
  branch: string;
  semester: string;
  cpi: string;
  interests: NonNullable<ProfileData["interests"]>;
  contact: Full<NonNullable<ProfileData["contact"]>>;
  education: EducationForm[];
  skills: string[];
  projects: ProjectForm[];
  links: Full<NonNullable<ProfileData["links"]>>;
  answers: AnswerForm[];
}

export type Part = keyof ProfileForm;
export type Edits = Partial<ProfileForm>;
export type Errors = Record<string, string>;

const NO_CONTACT: ProfileForm["contact"] = {
  first_name: "",
  last_name: "",
  phone: "",
  email: "",
  city: "",
  state: "",
  country: "",
};
const NO_LINKS: ProfileForm["links"] = { linkedin: "", github: "", portfolio: "", other: "" };
export const EMPTY_EDUCATION: EducationForm = {
  institution: "",
  degree: "",
  field: "",
  start_year: "",
  end_year: "",
  score: "",
};
export const EMPTY_PROJECT: ProjectForm = { title: "", description: "", link: "" };

const shown = (value: number | null | undefined) => (value == null ? "" : String(value));

export function toForm(data: ProfileData): ProfileForm {
  return {
    batch_year: shown(data.batch_year),
    branch: data.branch ?? "",
    semester: shown(data.semester),
    cpi: shown(data.cpi),
    interests: data.interests ?? [],
    contact: { ...NO_CONTACT, ...data.contact },
    education: (data.education ?? []).map((item) => ({
      institution: item.institution ?? "",
      degree: item.degree ?? "",
      field: item.field ?? "",
      start_year: shown(item.start_year),
      end_year: shown(item.end_year),
      score: item.score ?? "",
    })),
    skills: data.skills ?? [],
    projects: (data.projects ?? []).map((item) => ({ ...EMPTY_PROJECT, ...item })),
    links: { ...NO_LINKS, ...data.links },
    answers: data.answers ?? [],
  };
}

const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

/** The parts that differ from what is saved. */
export function changedParts(saved: ProfileForm, edits: Edits): Part[] {
  return (Object.keys(edits) as Part[]).filter((part) => !same(saved[part], edits[part]));
}

const isBlank = (item: object) => Object.values(item).every((value) => !String(value).trim());

/** Drops rows nobody typed in, so error messages match the rows on screen. */
export function withoutBlankRows(edits: Edits): Edits {
  const next = { ...edits };
  if (next.education) next.education = next.education.filter((item) => !isBlank(item));
  if (next.projects) next.projects = next.projects.filter((item) => !isBlank(item));
  if (next.answers) next.answers = next.answers.filter((item) => !isBlank(item));
  return next;
}

/** What to send for the edited parts, or the messages to show if they cannot be sent. */
export function toData(edits: Edits): { data: Partial<ProfileData>; errors: Errors } {
  const errors: Errors = {};
  const data: Partial<ProfileData> = {};

  const number = (path: string, text: string, min: number, max: number, whole = true) => {
    const typed = text.trim().replace(",", ".");
    if (!typed) return null;
    const value = Number(typed);
    if (Number.isNaN(value) || (whole && !Number.isInteger(value))) {
      errors[path] = whole ? "Enter a whole number" : "Enter a number, such as 8.25";
    } else if (value < min || value > max) {
      errors[path] = `Enter a number from ${min} to ${max}`;
    }
    return value;
  };

  if (edits.batch_year !== undefined) {
    data.batch_year = number("batch_year", edits.batch_year, 2000, 2100);
  }
  if (edits.branch !== undefined) data.branch = edits.branch.trim() || null;
  if (edits.semester !== undefined) data.semester = number("semester", edits.semester, 1, 12);
  if (edits.cpi !== undefined) data.cpi = number("cpi", edits.cpi, 0, 10, false);
  if (edits.interests) data.interests = edits.interests;
  if (edits.contact) data.contact = edits.contact;
  if (edits.links) data.links = edits.links;
  if (edits.skills) data.skills = edits.skills;
  if (edits.projects) data.projects = edits.projects;
  if (edits.education) {
    data.education = edits.education.map((item, at) => {
      const start_year = number(`education.${at}.start_year`, item.start_year, 1990, 2100);
      const end_year = number(`education.${at}.end_year`, item.end_year, 1990, 2100);
      if (start_year && end_year && end_year < start_year) {
        errors[`education.${at}.end_year`] = "This is before the start year";
      }
      return { ...item, start_year, end_year };
    });
  }
  if (edits.answers) {
    data.answers = edits.answers;
    edits.answers.forEach((item, at) => {
      if (!item.question.trim()) errors[`answers.${at}.question`] = "Enter the question";
      if (!item.answer.trim()) {
        errors[`answers.${at}.answer`] = "Enter your answer, or remove this question";
      }
    });
  }
  return { data, errors };
}
