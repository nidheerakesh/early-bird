/** Turns a status change into a sentence. */
import { formatTime, STATUS_LABELS } from "@/lib/format";
import type { ApplicationDetail } from "@/lib/types";

export type StatusEvent = ApplicationDetail["events"][number];

function what({ old_status, new_status, origin }: StatusEvent): string {
  const now = STATUS_LABELS[new_status];
  if (!old_status) {
    if (origin === "csv") return `Added as ${now} from a CSV file`;
    if (origin === "extension") return `Added as ${now} by the browser extension`;
    return `Added as ${now}`;
  }
  const moved =
    old_status === new_status
      ? `Recorded again as ${now}`
      : `Moved from ${STATUS_LABELS[old_status]} to ${now}`;
  if (origin === "auto")
    return new_status === "no_response"
      ? `${moved} after 30 days of silence`
      : `${moved} automatically`;
  if (origin === "csv") return `${moved} from a CSV file`;
  if (origin === "extension") return `${moved} by the browser extension`;
  return moved;
}

/** "Moved from Applied to Interview, 5 Jan 2027, 4:10 pm" */
export const describeEvent = (event: StatusEvent): string =>
  `${what(event)}, ${formatTime(event.at)}`;

export const newestFirst = (events: StatusEvent[]): StatusEvent[] =>
  [...events].sort((a, b) => Date.parse(b.at) - Date.parse(a.at));
