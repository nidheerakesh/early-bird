/** What each kind of source needs from an admin, and how it is typed. */
import type { Source, SourceKind } from "@/lib/types";

export type EditableKind = Extract<
  SourceKind,
  "greenhouse" | "lever" | "jsearch" | "adzuna" | "alert_email"
>;

interface KindForm {
  /** Shown in the list of kinds to add. */
  option: string;
  /** Where the value is kept in the source's config. */
  key: string;
  label: string;
  hint: string;
  many: boolean;
  /** Turns typed text into values. Throws a sentence to show when one is wrong. */
  parse: (text: string) => string[];
}

const lines = (text: string) => [
  ...new Set(
    text
      .split(/[\n,]/)
      .map((line) => line.trim())
      .filter(Boolean),
  ),
];

/** Accepts the short name, or the address of the company's job page that contains it. */
function companyName(text: string): string[] {
  const typed = text.trim();
  if (!typed) throw new Error("Enter the company’s short name");
  const path = /^(?:https?:\/\/)?[^/\s]+\.[^/\s]+\/(.*)$/i.exec(typed)?.[1];
  const name = (path ?? typed).split(/[/?#]/)[0];
  if (!/^[a-z0-9][a-z0-9_-]*$/i.test(name) || name === "embed") {
    throw new Error("Enter only the short name, made of letters, numbers and hyphens");
  }
  return [name];
}

function searches(text: string): string[] {
  const found = lines(text);
  if (found.length === 0) throw new Error("Enter at least one search");
  return found;
}

function domains(text: string): string[] {
  const found = lines(text).map((line) => line.replace(/^.*@/, "").toLowerCase());
  if (found.length === 0) throw new Error("Enter at least one domain");
  const wrong = found.find((line) => !/^[a-z0-9-]+(\.[a-z0-9-]+)+$/.test(line));
  if (wrong) throw new Error(`“${wrong}” is not a domain, such as example.com`);
  return found;
}

export const KIND_FORMS: Record<EditableKind, KindForm> = {
  greenhouse: {
    option: "Company feed on Greenhouse",
    key: "board",
    label: "Company’s short name on Greenhouse",
    hint: "The last part of the job page’s address: boards.greenhouse.io/short-name",
    many: false,
    parse: companyName,
  },
  lever: {
    option: "Company feed on Lever",
    key: "company",
    label: "Company’s short name on Lever",
    hint: "The last part of the job page’s address: jobs.lever.co/short-name",
    many: false,
    parse: companyName,
  },
  jsearch: {
    option: "Searches on JSearch",
    key: "queries",
    label: "Searches",
    hint: "One per line, such as: software intern in India. The free plan allows 200 requests a month, so keep the list short.",
    many: true,
    parse: searches,
  },
  adzuna: {
    option: "Searches on Adzuna",
    key: "queries",
    label: "Searches",
    hint: "One per line, such as: data analyst intern",
    many: true,
    parse: searches,
  },
  alert_email: {
    option: "Sender of alert emails",
    key: "sender_domains",
    label: "Sender domains",
    hint: "One per line: the part after @ in the sender’s address. Forwarded emails from other domains are ignored.",
    many: true,
    parse: domains,
  },
};

export const isEditable = (kind: SourceKind): kind is EditableKind => kind in KIND_FORMS;

export function configText(kind: EditableKind, config: Source["config"]): string {
  const value = config[KIND_FORMS[kind].key];
  return Array.isArray(value) ? value.join("\n") : typeof value === "string" ? value : "";
}

/** The config with the typed value in place. Other settings in it are kept. */
export function toConfig(
  kind: EditableKind,
  text: string,
  config: Source["config"] = {},
): Source["config"] {
  const { key, many, parse } = KIND_FORMS[kind];
  const values = parse(text);
  return { ...config, [key]: many ? values : values[0] };
}
