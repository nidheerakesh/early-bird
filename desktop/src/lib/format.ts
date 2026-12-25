/** Dates and labels, worded the same way everywhere. */
import type { ApplicationStatus, OpeningType, RoleCategory, WorkMode } from "./types";

const DAY = 86_400_000;

/** Today in India, as YYYY-MM-DD. */
export function today(now = new Date()): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" }).format(now);
}

export function daysUntil(day: string, from = today()): number {
  return Math.round((Date.parse(day) - Date.parse(from)) / DAY);
}

/** "15 Mar 2027" */
export function formatDay(day: string): string {
  return new Intl.DateTimeFormat("en-IN", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  }).format(new Date(`${day.slice(0, 10)}T00:00:00Z`));
}

/** "15 Mar 2027, 7:05 am", in India */
export function formatTime(time: string): string {
  return new Intl.DateTimeFormat("en-IN", {
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "numeric",
    minute: "2-digit",
    timeZone: "Asia/Kolkata",
  }).format(new Date(time));
}

/** "Closes today", "3 days left", "Closed 2 days ago" */
export function deadlineText(day: string, from = today()): string {
  const days = daysUntil(day, from);
  if (days === 0) return "Closes today";
  if (days === 1) return "1 day left";
  if (days > 1) return `${days} days left`;
  return days === -1 ? "Closed yesterday" : `Closed ${-days} days ago`;
}

export const TYPE_LABELS: Record<OpeningType, string> = {
  internship: "Internship",
  job: "Job",
  research: "Research program",
  fellowship: "Fellowship",
  hackathon: "Hackathon",
  competition: "Competition",
};

export const CATEGORY_LABELS: Record<RoleCategory, string> = {
  software: "Software",
  ml: "Machine learning",
  data: "Data",
  research: "Research",
  other: "Other",
};

export const WORK_MODE_LABELS: Record<WorkMode, string> = {
  onsite: "In person",
  remote: "Remote",
  hybrid: "Hybrid",
  unknown: "Not stated",
};

export const STATUS_LABELS: Record<ApplicationStatus, string> = {
  saved: "Saved",
  applied: "Applied",
  assessment: "Assessment",
  interview: "Interview",
  offer: "Offer",
  rejected: "Rejected",
  no_response: "No response",
  registered: "Registered",
  submitted: "Submitted",
  shortlisted: "Shortlisted",
  won: "Won",
  not_selected: "Not selected",
};

export const JOB_STATUSES: ApplicationStatus[] = [
  "saved",
  "applied",
  "assessment",
  "interview",
  "offer",
  "rejected",
  "no_response",
];

export const EVENT_STATUSES: ApplicationStatus[] = [
  "saved",
  "registered",
  "submitted",
  "shortlisted",
  "won",
  "not_selected",
];
