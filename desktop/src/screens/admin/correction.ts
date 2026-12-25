/** An opening as typed in the correction form, and the changes that go to the server. */
import type { CorrectOpening, Opening } from "@/lib/types";

const TEXT = [
  "type",
  "status",
  "organisation",
  "role",
  "role_category",
  "location",
  "work_mode",
  "eligibility_text",
  "stipend",
  "official_url",
  "prize",
] as const;
const FLAGS = ["dates_expected", "is_unpaid"] as const;
/** Empty means "not known", which is sent as null. */
const OPTIONAL = [
  "opening_date",
  "deadline",
  "dates_source_url",
  "event_start",
  "event_end",
] as const;
const NUMBERS = ["min_cpi", "team_size_min", "team_size_max"] as const;
const LISTS = ["eligible_batches", "eligible_branches", "eligible_semesters"] as const;

type TextName =
  | (typeof TEXT)[number]
  | (typeof OPTIONAL)[number]
  | (typeof NUMBERS)[number]
  | (typeof LISTS)[number];
export type CorrectionForm = Record<TextName, string> & Record<(typeof FLAGS)[number], boolean>;
export type FieldName = keyof CorrectionForm;

export function toCorrectionForm(opening: Opening): CorrectionForm {
  const form: Record<string, string | boolean> = {};
  for (const name of TEXT) form[name] = opening[name];
  for (const name of FLAGS) form[name] = opening[name];
  for (const name of OPTIONAL) form[name] = opening[name] ?? "";
  for (const name of NUMBERS) form[name] = opening[name]?.toString() ?? "";
  for (const name of LISTS) form[name] = opening[name].join(", ");
  return form as CorrectionForm;
}

const isLink = (text: string) => /^https?:\/\/\S+$/i.test(text);

/** Only the fields that differ from the opening, since every sent field outlives later scans. */
export function toCorrection(
  opening: Opening,
  form: CorrectionForm,
): { body: CorrectOpening; errors: Partial<Record<FieldName, string>> } {
  const before = toCorrectionForm(opening);
  const errors: Partial<Record<FieldName, string>> = {};
  const body: Record<string, unknown> = {};
  const typed = (name: TextName) => form[name].trim();
  const changed = (name: FieldName) =>
    typeof form[name] === "string"
      ? typed(name as TextName) !== before[name]
      : form[name] !== before[name];

  for (const name of [...TEXT, ...FLAGS]) {
    if (changed(name)) body[name] = typeof form[name] === "string" ? form[name].trim() : form[name];
  }
  for (const name of OPTIONAL) if (changed(name)) body[name] = typed(name) || null;

  for (const name of NUMBERS) {
    if (!changed(name)) continue;
    const text = typed(name);
    const value = text ? Number(text) : null;
    const whole = name !== "min_cpi";
    if (
      value !== null &&
      (Number.isNaN(value) || value < 0 || (whole && !Number.isInteger(value)))
    ) {
      errors[name] = whole ? "Enter a whole number" : "Enter a number, such as 7.5";
    } else if (name === "min_cpi" && value !== null && value > 10) {
      errors[name] = "Enter a number from 0 to 10";
    }
    body[name] = value;
  }
  for (const name of LISTS) {
    if (!changed(name)) continue;
    const items = [
      ...new Set(
        typed(name)
          .split(",")
          .map((item) => item.trim())
          .filter(Boolean),
      ),
    ];
    if (name === "eligible_branches") {
      body[name] = items;
      continue;
    }
    const [min, max, example] =
      name === "eligible_batches" ? [2000, 2100, "2027, 2028"] : [1, 12, "5, 6"];
    const values = items.map(Number);
    if (values.some((value) => !Number.isInteger(value) || value < min || value > max)) {
      errors[name] = `Enter numbers with commas between them, such as ${example}`;
    }
    body[name] = values;
  }

  for (const name of ["organisation", "role"] as const) {
    if (!typed(name) && changed(name)) errors[name] = "This cannot be empty";
  }
  if (changed("official_url") && !isLink(typed("official_url"))) {
    errors.official_url = "Enter a full web address, starting with https://";
  }
  if (
    typed("dates_source_url") &&
    changed("dates_source_url") &&
    !isLink(typed("dates_source_url"))
  ) {
    errors.dates_source_url = "Enter a full web address, starting with https://";
  }
  const touchedDates = (["opening_date", "deadline", "dates_source_url"] as const).some(changed);
  if (touchedDates && (typed("opening_date") || typed("deadline")) && !typed("dates_source_url")) {
    errors.dates_source_url = "Add the page that states the dates";
  }
  const inOrder = (from: TextName, to: TextName, message: string) => {
    if ((changed(from) || changed(to)) && typed(from) && typed(to) && typed(to) < typed(from)) {
      errors[to as FieldName] ??= message;
    }
  };
  inOrder("opening_date", "deadline", "The deadline is before the opening date");
  inOrder("event_start", "event_end", "The event ends before it starts");
  if (
    (changed("team_size_min") || changed("team_size_max")) &&
    typed("team_size_min") &&
    typed("team_size_max") &&
    Number(typed("team_size_max")) < Number(typed("team_size_min"))
  ) {
    errors.team_size_max ??= "This is less than the smallest team";
  }
  return { body: body as CorrectOpening, errors };
}
