/** Desktop alerts 3 days and 1 day before the deadline of anything saved but not applied for. */
import { useEffect, useRef } from "react";
import { bridge } from "@/lib/bridge";
import { daysUntil, formatDay, today } from "@/lib/format";
import type { Application } from "@/lib/types";

/** Named "user." so that signing out deletes it. */
export const SHOWN_SETTING = "user.deadline-alerts";
/** From this many on, one notification covers them all. */
const GROUP_FROM = 3;
const NAMED_IN_GROUP = 3;

export interface Due {
  application: Application;
  days: number;
}

/**
 * What to show now, and what to remember afterwards. Someone who opens the app late sees only the
 * most urgent step: with 1 day left, the 3-day alert is no longer news.
 */
export function dueAlerts(
  applications: Application[],
  shown: string[],
  day: string,
): { due: Due[]; shown: string[] } {
  const seen = new Set(shown);
  const due: Due[] = [];
  const next: string[] = [];
  for (const application of applications) {
    const { id, deadline, status } = application;
    if (!deadline) continue;
    const days = daysUntil(deadline, day);
    if (days < 0) continue;
    // Kept until the deadline passes, also when the status changes and changes back.
    for (const step of [3, 1]) {
      const name = `${id} ${deadline} ${step}`;
      if (seen.has(name)) next.push(name);
    }
    if (status !== "saved" || days > 3) continue;
    const name = `${id} ${deadline} ${days <= 1 ? 1 : 3}`;
    if (seen.has(name)) continue;
    due.push({ application, days });
    next.push(name);
  }
  due.sort((a, b) => a.days - b.days);
  return { due, shown: next };
}

function when(days: number): string {
  if (days === 0) return "today";
  return days === 1 ? "tomorrow" : `in ${days} days`;
}

export function toNotifications(due: Due[]): { title: string; body: string }[] {
  if (due.length < GROUP_FROM) {
    return due.map(({ application, days }) => ({
      title: `Closes ${when(days)}: ${application.role}`,
      // Some hackathons name no organiser.
      body: `${[application.organisation, formatDay(application.deadline as string)].filter(Boolean).join(", ")}. You saved this and haven't applied yet.`,
    }));
  }
  const named = due
    .slice(0, NAMED_IN_GROUP)
    .map(
      ({ application, days }) => `${application.organisation || application.role} (${when(days)})`,
    );
  const rest = due.length - named.length;
  return [
    {
      title: `${due.length} saved openings close soon`,
      body: `${named.join(", ")}${rest > 0 ? ` and ${rest} more` : ""}.`,
    },
  ];
}

export async function showDueAlerts(applications: Application[], day = today()): Promise<void> {
  const before = readShown(await bridge.getSetting(SHOWN_SETTING));
  const { due, shown } = dueAlerts(applications, before, day);
  for (const { title, body } of toNotifications(due)) await bridge.notify(title, body);
  // Saved last: an alert that couldn't be shown is tried again.
  if (shown.join() !== before.join()) await bridge.setSetting(SHOWN_SETTING, JSON.stringify(shown));
}

function readShown(text: string | null): string[] {
  try {
    const value: unknown = JSON.parse(text ?? "[]");
    return Array.isArray(value) ? value.filter((item) => typeof item === "string") : [];
  } catch {
    return [];
  }
}

/** Looks at the offline copy each time `round` goes up, which is after every try to sync. */
export function useDeadlineAlerts(applications: Application[] | undefined, round: number): void {
  const queue = useRef(Promise.resolve());
  useEffect(() => {
    if (!applications || round === 0) return;
    // One after the other, so two rounds can't both show the same alert.
    queue.current = queue.current
      .then(() => showDueAlerts(applications))
      .catch(() => undefined);
  }, [applications, round]);
}
