/** The user's saved details as the answers a form can ask for. Nothing here is worked out or guessed. */
import type { Profile } from "../shared/types";

export type Detail =
  | "firstName"
  | "lastName"
  | "fullName"
  | "email"
  | "phone"
  | "city"
  | "state"
  | "country"
  | "location"
  | "college"
  | "degree"
  | "branch"
  | "graduationYear"
  | "semester"
  | "cpi"
  | "skills"
  | "linkedin"
  | "github"
  | "portfolio"
  | "otherLink";

export interface Saved {
  value: string;
  /** Why the user should look at it even though it was filled. */
  doubt?: string;
}

export const DETAIL_NAMES: Record<Detail, string> = {
  firstName: "first name",
  lastName: "last name",
  fullName: "name",
  email: "email address",
  phone: "phone number",
  city: "city",
  state: "state",
  country: "country",
  location: "location",
  college: "college",
  degree: "degree",
  branch: "branch",
  graduationYear: "graduation year",
  semester: "semester",
  cpi: "CPI",
  skills: "skills",
  linkedin: "LinkedIn link",
  github: "GitHub link",
  portfolio: "portfolio link",
  otherLink: "other link",
};

/** The entry with the latest end year. When that does not settle it, the user has to check. */
function currentEducation(profile: Profile): {
  entry: Profile["education"][number] | null;
  sure: boolean;
} {
  const entries = profile.education;
  if (entries.length <= 1) return { entry: entries[0] ?? null, sure: true };
  const sorted = [...entries].sort((a, b) => (b.end_year ?? 0) - (a.end_year ?? 0));
  const [first, second] = sorted as [(typeof entries)[0], (typeof entries)[0]];
  const sure =
    entries.every((entry) => entry.end_year !== null) && first.end_year !== second.end_year;
  return { entry: first, sure };
}

export function savedDetails(profile: Profile, signInEmail: string): Record<Detail, Saved> {
  const { contact, links } = profile;
  const { entry, sure } = currentEducation(profile);
  const educationDoubt = sure ? undefined : "You saved more than one course of study.";
  const text = (value: string | null | undefined, doubt?: string): Saved => {
    const trimmed = (value ?? "").trim();
    return doubt && trimmed ? { value: trimmed, doubt } : { value: trimmed };
  };
  const number = (value: number | null) => text(value === null ? "" : String(value));
  const first = contact.first_name.trim();
  const last = contact.last_name.trim();
  return {
    firstName: text(first),
    lastName: text(last),
    fullName: text(
      [first, last].filter(Boolean).join(" "),
      first && last ? undefined : "Only part of your name is saved.",
    ),
    email: text(contact.email || signInEmail),
    phone: text(contact.phone),
    city: text(contact.city),
    state: text(contact.state),
    country: text(contact.country),
    location: text(
      [contact.city, contact.state, contact.country]
        .map((part) => part.trim())
        .filter(Boolean)
        .join(", "),
    ),
    college: text(entry?.institution, educationDoubt),
    degree: text(entry?.degree, educationDoubt),
    branch: profile.branch ? text(profile.branch) : text(entry?.field, educationDoubt),
    graduationYear: number(profile.batch_year),
    semester: number(profile.semester),
    cpi: number(profile.cpi),
    skills: text(
      profile.skills
        .map((skill) => skill.trim())
        .filter(Boolean)
        .join(", "),
    ),
    linkedin: text(links.linkedin),
    github: text(links.github),
    portfolio: text(links.portfolio),
    otherLink: text(links.other),
  };
}
