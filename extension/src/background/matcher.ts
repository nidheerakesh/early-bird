/** Decides, for each question on a form, whether a saved detail answers it. */
import type { Platform } from "../shared/sites";
import { findOption, normalise } from "../shared/text";
import type { Field, Profile, Scan, Step } from "../shared/types";
import { findAnswer } from "./answers";
import { type Detail, DETAIL_NAMES, type Saved, savedDetails } from "./details";
import { offLimits } from "./off-limits";

export type Match = { detail: Detail; certain: boolean };

/** https://html.spec.whatwg.org/multipage/form-control-infrastructure.html#autofill */
const AUTOCOMPLETE: Record<string, Detail> = {
  "given-name": "firstName",
  "family-name": "lastName",
  name: "fullName",
  email: "email",
  tel: "phone",
  "tel-national": "phone",
  "address-level2": "city",
  "address-level1": "state",
  "country-name": "country",
  country: "country",
};

/** Names and ids whose meaning on that platform is known. */
const PLATFORM_FIELDS: Record<Platform, Record<string, Detail>> = {
  greenhouse: {
    first_name: "firstName",
    last_name: "lastName",
    email: "email",
    phone: "phone",
    "job_application[first_name]": "firstName",
    "job_application[last_name]": "lastName",
    "job_application[email]": "email",
    "job_application[phone]": "phone",
    "candidate-location": "location",
  },
  lever: {
    name: "fullName",
    email: "email",
    phone: "phone",
    location: "location",
    "urls[linkedin]": "linkedin",
    "urls[github]": "github",
    "urls[portfolio]": "portfolio",
    "urls[other]": "otherLink",
  },
  // Google's names are only numbers.
  "google-forms": {},
};

/** Whole labels, after `bareLabel`. Only these are certain without any other sign. */
const LABELS: Record<Detail, string[]> = {
  firstName: ["first name", "given name", "legal first name", "firstname"],
  lastName: ["last name", "surname", "family name", "legal last name", "lastname"],
  fullName: [
    "name",
    "full name",
    "legal name",
    "full legal name",
    "legal full name",
    "candidate name",
    "applicant name",
    "student name",
    "name of the candidate",
    "name of the applicant",
    "name of the student",
  ],
  email: [
    "email",
    "email address",
    "e mail",
    "e mail address",
    "email id",
    "mail id",
    "confirm email",
    "confirm email address",
    "confirm your email",
  ],
  phone: [
    "phone",
    "phone number",
    "phone no",
    "mobile",
    "mobile number",
    "mobile no",
    "mobile phone",
    "contact number",
    "contact no",
    "telephone",
    "telephone number",
    "cell phone",
  ],
  city: ["city", "current city", "city of residence"],
  state: ["state", "current state", "state of residence"],
  country: ["country", "current country", "country of residence"],
  location: ["location", "current location", "location city", "city and state", "city state"],
  college: [
    "college",
    "university",
    "school",
    "institute",
    "institution",
    "college name",
    "university name",
    "institute name",
    "institution name",
    "school name",
    "name of college",
    "name of university",
    "name of institute",
    "name of institution",
    "name of the college",
    "name of the institute",
    "current college",
    "current university",
    "college university",
    "university college",
    "college university name",
  ],
  degree: ["degree", "degree program", "degree programme", "current degree", "degree name"],
  branch: [
    "branch",
    "discipline",
    "major",
    "field of study",
    "area of study",
    "specialization",
    "specialisation",
    "branch of study",
    "stream",
    "department",
    "branch department",
    "branch specialization",
  ],
  graduationYear: [
    "graduation year",
    "year of graduation",
    "graduating year",
    "expected graduation year",
    "expected year of graduation",
    "passing year",
    "year of passing",
    "passout year",
    "pass out year",
    "passing out year",
    "batch",
    "batch year",
    "graduation batch",
  ],
  semester: ["semester", "current semester"],
  cpi: ["cpi", "cgpa", "current cgpa", "current cpi", "cgpa cpi", "cpi cgpa"],
  skills: ["skills", "technical skills", "key skills", "skill set", "skillset"],
  linkedin: [
    "linkedin",
    "linkedin profile",
    "linkedin url",
    "linkedin link",
    "linkedin profile url",
    "linkedin profile link",
    "link to linkedin profile",
  ],
  github: [
    "github",
    "github profile",
    "github url",
    "github link",
    "github profile url",
    "github profile link",
    "link to github profile",
  ],
  portfolio: [
    "portfolio",
    "portfolio url",
    "portfolio link",
    "portfolio website",
    "website",
    "personal website",
    "website url",
    "personal website url",
  ],
  otherLink: ["other website", "other url", "other link"],
};

/** Words that hint at a detail inside a longer label. A hint is shown to the user, never filled. */
const HINTS: [Detail, RegExp][] = [
  ["firstName", /\b(first|given) name\b/],
  ["lastName", /\b(last|family) name\b|\bsurname\b/],
  ["fullName", /\bfull name\b|\blegal name\b/],
  ["email", /\be ?mail\b/],
  ["phone", /\b(phone|mobile|whatsapp|telephone|contact) ?(number|no)?\b/],
  ["linkedin", /\blinkedin\b/],
  ["github", /\bgithub\b/],
  ["portfolio", /\b(portfolio|website)\b/],
  ["cpi", /\b(cpi|s?c?gpa|grade point)\b/],
  ["graduationYear", /\b(graduat\w+|passing|pass ?out|batch)\b/],
  ["semester", /\bsemester\b/],
  ["college", /\b(college|university|institut\w+)\b/],
  ["degree", /\bdegree\b/],
  ["branch", /\b(branch|major|discipline|speciali[sz]ation|stream)\b/],
  ["skills", /\bskills?\b/],
  ["location", /\b(location|located|based)\b/],
  ["city", /\bcity\b/],
  ["country", /\bcountry\b/],
];

/** Someone or something else's details, so none of the user's own fit. */
const SOMEONE_ELSE =
  /\b(refer\w*|reference|manager|supervisor|mentor|professor|parents?|father\w*|mother\w*|guardian\w*|spouse|emergency|friend\w*|colleague|recruiter|employee|employer|company|organi[sz]ation|team|teammate\w*|member\w*|leader|partner|nominee|bank|project|event|file|user ?name|nick ?name|middle|previous|former|last)\b/;

/** The same kind of detail, but maybe not the one that is saved. */
const NARROWED =
  /\b(alternat\w+|secondary|second|additional|other|work|office|official|college|institut\w+|university|student|personal|preferred|permanent|home|whatsapp|10th|12th|xii?|ug|pg)\b/;

const HARMLESS_ASIDE =
  /^(optional|required|with country code|including country code|incl country code|include country code|out of 10|on a 10 point scale|10 point scale|url|link|legal|full|in full|as per .*|as on .*|if any|if available|if applicable|city|yyyy)$/;

/** "Please enter your phone number (with country code)" → "phone number". */
function bareLabel(label: string): { words: string; aside: boolean } {
  const asides = [...label.matchAll(/[([]([^)\]]*)[)\]]/g)].map((match) => normalise(match[1]!));
  const words = normalise(label.replace(/[([][^)\]]*[)\]]/g, " "))
    .replace(/^(please )?(enter|provide|share|type|write|give|mention|fill in|add)( us)? /, "")
    .replace(/^what (is|are) /, "")
    .replace(/^whats /, "")
    .replace(/^(your|the) /, "")
    .replace(/ (here|below)$/, "");
  return { words, aside: asides.some((text) => text !== "" && !HARMLESS_ASIDE.test(text)) };
}

function byAutocomplete(value: string): Detail | null {
  const last = value.trim().toLowerCase().split(/\s+/).at(-1) ?? "";
  return AUTOCOMPLETE[last] ?? null;
}

function byName(platform: Platform, field: Field): { detail: Detail; known: boolean } | null {
  for (const raw of [field.name, field.id]) {
    const detail = PLATFORM_FIELDS[platform][raw.toLowerCase()];
    if (detail) return { detail, known: true };
  }
  for (const raw of [field.name, field.id]) {
    const words = normalise(raw.replace(/([a-z])([A-Z])/g, "$1 $2").replace(/_/g, " "));
    const found = exactLabel(words);
    if (found) return { detail: found, known: false };
  }
  return null;
}

function exactLabel(words: string): Detail | null {
  for (const [detail, labels] of Object.entries(LABELS) as [Detail, string[]][]) {
    if (labels.includes(words)) return detail;
  }
  return null;
}

/**
 * Certain when the whole label is a known one and nothing contradicts it, or when the page itself
 * says what the field is and the label agrees. Anything less is only a hint.
 */
export function matchDetail(platform: Platform, field: Field): Match | null {
  const { words, aside } = bareLabel(field.label);
  const label = exactLabel(words);
  if (!label && SOMEONE_ELSE.test(words.replace(/\blast name\b/g, ""))) return null;

  const auto = byAutocomplete(field.autocomplete);
  const name = byName(platform, field);
  const signs = [auto, name?.detail].filter((sign): sign is Detail => !!sign);

  if (label) {
    const agrees = signs.every((sign) => sign === label);
    return { detail: label, certain: agrees && !aside };
  }
  const hints = words.split(" ").length <= 12 ? HINTS.filter(([, hint]) => hint.test(words)) : [];
  const sign = signs[0];
  if (sign && signs.every((other) => other === sign)) {
    if (!words) return { detail: sign, certain: true };
    const agrees = hints.some(([detail]) => detail === sign);
    return { detail: sign, certain: agrees && !aside && (!!name?.known || !NARROWED.test(words)) };
  }
  return hints[0] ? { detail: hints[0][0], certain: false } : null;
}

const CHOICES = new Set<Field["kind"]>(["select", "radio", "checkboxes"]);

function short(text: string): string {
  return text.length > 60 ? `${text.slice(0, 57)}…` : text;
}

/** Splits a saved list only when every part is one of the options. */
function pickOptions(field: Field, answer: string): string[] | null {
  const whole = findOption(field.options, answer);
  if (whole >= 0) return [field.options[whole]!];
  if (field.kind !== "checkboxes") return null;
  for (const separator of [/\n+/, /;/, /,/]) {
    const parts = answer
      .split(separator)
      .map((part) => part.trim())
      .filter(Boolean);
    const found = parts.map((part) => findOption(field.options, part));
    if (parts.length > 1 && found.every((at) => at >= 0)) return found.map((at) => field.options[at]!);
  }
  return null;
}

function fill(field: Field, value: string, near: string): Step {
  const { key } = field;
  if (CHOICES.has(field.kind)) {
    const values = pickOptions(field, value);
    if (!values) {
      return { key, status: "look", note: `You saved “${short(value)}”, which is not in the list.` };
    }
    return { key, values, status: near ? "look" : "filled", note: near };
  }
  return { key, values: [value], status: near ? "look" : "filled", note: near };
}

function empty(field: Field, note: string): Step {
  return field.required
    ? { key: field.key, status: "missing", note }
    : { key: field.key, status: "optional", note };
}

function withScheme(value: string): string {
  return /^[\w-]+(\.[\w-]+)+(\/|$)/.test(value) ? `https://${value}` : value;
}

function doubtAbout(match: Match, saved: Saved, field: Field): string {
  if (saved.doubt) return saved.doubt;
  if (match.detail === "phone" && /country code/i.test(field.label) && !/^\+/.test(saved.value)) {
    return "Your saved number has no country code.";
  }
  return "";
}

const RESUME = /\b(resume|cv|curriculum vitae)\b/;
const NOT_RESUME = /\b(cover letter|transcript|marksheet|certificate|photo\w*|portfolio)\b/;

export function isResumeQuestion(field: Field): boolean {
  if (field.kind !== "file" && field.kind !== "file-button") return false;
  const label = normalise(field.label.normalize("NFD").replace(/\p{M}/gu, ""));
  if (NOT_RESUME.test(label)) return false;
  return RESUME.test(label) || (!label && RESUME.test(normalise(`${field.name} ${field.id}`)));
}

function plan(
  platform: Platform,
  field: Field,
  details: Record<Detail, Saved>,
  answers: Profile["answers"],
): Step {
  const { key } = field;
  if (field.state === "theirs") return { key, status: "kept", note: "You had already answered this." };
  const forbidden = offLimits(field);
  if (forbidden) return { key, status: "yours", note: forbidden };
  if (field.kind === "file" || field.kind === "file-button") {
    return empty(field, "Attach this file yourself.");
  }

  const answer = findAnswer(field.label, answers);
  if (answer.kind === "exact") return fill(field, answer.answer, "");

  const match = matchDetail(platform, field);
  const what = match ? DETAIL_NAMES[match.detail] : "";
  if (match?.certain) {
    const saved = details[match.detail];
    if (!saved.value) return empty(field, `Your ${what} is not in your saved profile.`);
    if (match.detail === "cpi" && /out of (4|5|100)\b|\b(4|5)[. ]0|percent|%/i.test(field.label)) {
      return { key, status: "look", note: "This asks for a different scale from your saved CPI." };
    }
    const value = field.inputType === "url" ? withScheme(saved.value) : saved.value;
    return fill(field, value, doubtAbout(match, saved, field));
  }
  if (answer.kind === "near") {
    return fill(field, answer.answer, `Filled from your answer to “${short(answer.question)}”.`);
  }
  if (answer.kind === "similar") {
    return {
      key,
      status: "look",
      note: `Close to your saved question “${short(answer.question)}”, but not the same. It was not filled.`,
    };
  }
  if (match) {
    return { key, status: "look", note: `This may ask for your ${what}. It was not filled.` };
  }
  return empty(field, "Nothing saved answers this.");
}

export function planForm(scan: Scan, profile: Profile, signInEmail: string): Step[] {
  const details = savedDetails(profile, signInEmail);
  return scan.fields.map((field) => plan(scan.platform, field, details, profile.answers));
}
