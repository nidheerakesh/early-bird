/** How an opening's facts are worded in the list and in the details. */
import { deadlineText, daysUntil, formatDay, today, WORK_MODE_LABELS } from "@/lib/format";
import type { Opening, WorkMode } from "@/lib/types";
import { isSoon, kindOf } from "../applications/shared";

const EVENT_MODES: Record<WorkMode, string> = {
  onsite: "In person",
  remote: "Online",
  hybrid: "Online and in person",
  unknown: "",
};

export function modeText({ type, work_mode }: Opening): string {
  if (kindOf(type) === "event") return EVENT_MODES[work_mode];
  return work_mode === "unknown" ? "" : WORK_MODE_LABELS[work_mode];
}

export function teamText({ team_size_min: min, team_size_max: max }: Opening): string {
  if (max === 1) return "Individual";
  if (min && max) return min === max ? `Teams of ${min}` : `Teams of ${min} to ${max}`;
  if (max) return `Teams of up to ${max}`;
  if (min && min > 1) return `Teams of ${min} or more`;
  return "";
}

export function eventDays({ event_start: start, event_end: end }: Opening): string {
  if (!start) return end ? `Until ${formatDay(end)}` : "";
  return !end || end === start ? formatDay(start) : `${formatDay(start)} to ${formatDay(end)}`;
}

/** The facts under an opening's name in the list. Missing ones are left out here. */
export function rowFacts(opening: Opening): string[] {
  const event = kindOf(opening.type) === "event";
  const facts = event
    ? [
        modeText(opening),
        opening.location,
        eventDays(opening),
        teamText(opening),
        opening.prize && `Prize ${opening.prize}`,
      ]
    : [opening.location, modeText(opening), opening.stipend];
  // "Remote, Remote" helps nobody.
  return facts.filter(
    (fact, at) =>
      fact && facts.findIndex((other) => other.toLowerCase() === fact.toLowerCase()) === at,
  );
}

export interface DeadlineWords {
  main: string;
  sub: string;
  tone: "today" | "soon" | "plain" | "quiet";
}

export function deadlineWords(opening: Opening, from = today()): DeadlineWords {
  const { deadline, opening_date: opens, status } = opening;
  const past = (day: string) => daysUntil(day, from) < 0;

  if (opening.dates_expected) {
    let sub = "Dates not announced yet";
    if (deadline)
      sub = past(deadline)
        ? `Last round closed ${formatDay(deadline)}`
        : `May close around ${formatDay(deadline)}`;
    else if (opens)
      sub = past(opens)
        ? `Last round opened ${formatDay(opens)}`
        : `May open around ${formatDay(opens)}`;
    return { main: "Expected", sub, tone: "plain" };
  }
  if (status === "closed")
    return {
      main: deadline && past(deadline) ? deadlineText(deadline, from) : "Closed",
      sub: deadline ? formatDay(deadline) : "",
      tone: "quiet",
    };
  if (status === "upcoming")
    return {
      main: opens ? `Opens ${formatDay(opens)}` : "Not open yet",
      sub: deadline ? `Closes ${formatDay(deadline)}` : "No deadline given",
      tone: "plain",
    };
  if (!deadline) return { main: "No deadline given", sub: "", tone: "quiet" };
  if (past(deadline))
    return { main: deadlineText(deadline, from), sub: formatDay(deadline), tone: "quiet" };
  const soon = isSoon(deadline, from);
  return {
    main: deadlineText(deadline, from),
    sub: soon && deadline !== from ? `Closing soon, ${formatDay(deadline)}` : formatDay(deadline),
    tone: deadline === from ? "today" : soon ? "soon" : "plain",
  };
}
