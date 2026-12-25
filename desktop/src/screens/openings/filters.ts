/** The list's filters: kept in the page address, sent to the server, and applied here offline. */
import type { Query } from "@/lib/bridge";
import { CATEGORY_LABELS, today, TYPE_LABELS, WORK_MODE_LABELS } from "@/lib/format";
import type { Opening, OpeningStatus, OpeningType, RoleCategory, WorkMode } from "@/lib/types";

export const STATUS_WORDS: Record<OpeningStatus, string> = {
  open: "Open",
  upcoming: "Upcoming",
  closed: "Closed",
};

export const DEADLINE_WORDS = {
  "7": "In the next 7 days",
  "14": "In the next 14 days",
  "30": "In the next 30 days",
};
export type Within = keyof typeof DEADLINE_WORDS;

export interface Filters {
  q: string;
  location: string;
  types: OpeningType[];
  fields: RoleCategory[];
  modes: WorkMode[];
  statuses: OpeningStatus[];
  within: Within | null;
  sort: "deadline" | "newest";
  showAll: boolean;
}

const known = <T extends string>(
  params: URLSearchParams,
  name: string,
  labels: Record<T, string>,
) => params.getAll(name).filter((value): value is T => Object.hasOwn(labels, value));

export function readFilters(params: URLSearchParams): Filters {
  return {
    q: (params.get("q") ?? "").slice(0, 100),
    location: (params.get("location") ?? "").slice(0, 100),
    types: known(params, "type", TYPE_LABELS),
    fields: known(params, "field", CATEGORY_LABELS),
    modes: known(params, "mode", WORK_MODE_LABELS),
    statuses: known(params, "status", STATUS_WORDS),
    within: known(params, "within", DEADLINE_WORDS)[0] ?? null,
    sort: params.get("sort") === "newest" ? "newest" : "deadline",
    showAll: params.get("all") === "1",
  };
}

export function writeFilters(filters: Filters): URLSearchParams {
  const params = new URLSearchParams();
  if (filters.q) params.set("q", filters.q);
  if (filters.location) params.set("location", filters.location);
  for (const type of filters.types) params.append("type", type);
  for (const field of filters.fields) params.append("field", field);
  for (const mode of filters.modes) params.append("mode", mode);
  for (const status of filters.statuses) params.append("status", status);
  if (filters.within) params.set("within", filters.within);
  if (filters.sort === "newest") params.set("sort", "newest");
  if (filters.showAll) params.set("all", "1");
  return params;
}

/** The sort order and "Show all" stay: they are not what makes a search come up empty. */
export const clearFilters = (filters: Filters): Filters => ({
  ...readFilters(new URLSearchParams()),
  sort: filters.sort,
  showAll: filters.showAll,
});

export const isFiltered = (filters: Filters): boolean =>
  Boolean(
    filters.q ||
    filters.location ||
    filters.within ||
    filters.types.length ||
    filters.fields.length ||
    filters.modes.length ||
    filters.statuses.length,
  );

function lastDay(within: Within, from: string): string {
  return new Date(Date.parse(from) + Number(within) * 86_400_000).toISOString().slice(0, 10);
}

const some = (values: string[]) => (values.length ? values : undefined);

export function toQuery(filters: Filters, limit: number, from = today()): Query {
  return {
    q: filters.q || undefined,
    location: filters.location || undefined,
    type: some(filters.types),
    role_category: some(filters.fields),
    work_mode: some(filters.modes),
    status: some(filters.statuses),
    deadline_before: filters.within ? lastDay(filters.within, from) : undefined,
    show_all: filters.showAll || undefined,
    sort: filters.sort,
    limit,
  };
}

const has = (text: string, part: string) => text.toLowerCase().includes(part.toLowerCase());

/** The same filters on the offline copy, read as the server reads them. */
export function filterCopy(openings: Opening[], filters: Filters, from = today()) {
  const end = filters.within && lastDay(filters.within, from);
  const past = (day: string | null) => day !== null && day < from;
  // Last year's dates say nothing about when this round closes.
  const closes = (opening: Opening) =>
    opening.dates_expected && past(opening.deadline) ? null : opening.deadline;
  // The copy can be days old, so a deadline that passed since then closes an opening here too.
  const statusNow = (opening: Opening) => (past(closes(opening)) ? "closed" : opening.status);
  const words = filters.q.split(/\s+/).filter(Boolean);
  const place = filters.location.trim();
  const matching = openings.filter(
    (opening) =>
      words.every((word) => has(opening.organisation, word) || has(opening.role, word)) &&
      (!place ||
        has(opening.location, place) ||
        (place.toLowerCase() === "remote" && opening.work_mode === "remote")) &&
      (!filters.types.length || filters.types.includes(opening.type)) &&
      (!filters.fields.length || filters.fields.includes(opening.role_category)) &&
      (!filters.modes.length || filters.modes.includes(opening.work_mode)) &&
      (filters.statuses.length
        ? filters.statuses.includes(statusNow(opening))
        : statusNow(opening) !== "closed") &&
      (!end || (closes(opening) ?? "9999") <= end),
  );
  const items = filters.showAll
    ? matching
    : matching.filter((opening) => opening.eligibility !== "ineligible");
  const byNewest = (a: Opening, b: Opening) =>
    Date.parse(b.first_seen_at) - Date.parse(a.first_seen_at);
  const byDeadline = (a: Opening, b: Opening) =>
    (closes(a) ?? "9999").localeCompare(closes(b) ?? "9999") || byNewest(a, b);
  return {
    items: items.sort(filters.sort === "newest" ? byNewest : byDeadline),
    total: items.length,
    hidden_ineligible: matching.length - items.length,
  };
}
