/** Parts of an opening shown both in the list and in the details. */
import { bridge } from "@/lib/bridge";
import { keys, useChange } from "@/lib/api";
import { TYPE_LABELS } from "@/lib/format";
import type { ApplicationDetail, ApplicationStatus, Opening } from "@/lib/types";
import { cx, Tag } from "@/ui";
import { ExternalLink } from "../applications/shared";
import { type DeadlineWords, deadlineWords } from "./words";

/** Saves an opening, or marks it as applied. Doing it again updates the same application. */
export const useTrack = () =>
  useChange<
    {
      opening_id: string;
      status: ApplicationStatus;
      applied_on?: string;
      resume_id?: string | null;
    },
    ApplicationDetail
  >(
    (body) => bridge.request("POST", "/applications/from-opening", { body }),
    [keys.openings, keys.applications],
  );

/** Goes inside a wrapping row, which may hold other facts too. */
export function Labels({ opening }: { opening: Opening }) {
  return (
    <>
      <Tag>{TYPE_LABELS[opening.type]}</Tag>
      {opening.status === "closed" && <Tag>Closed</Tag>}
      {opening.is_unpaid && <Tag tone="warning">Unpaid</Tag>}
      {opening.is_private && <Tag>From your alerts</Tag>}
    </>
  );
}

/** Nothing when the user can apply: that is the usual case. */
export function EligibilityNote({ opening }: { opening: Opening }) {
  if (opening.eligibility === "eligible") return null;
  const unclear = opening.eligibility === "unclear";
  return (
    <p>
      <span className={cx("font-semibold", !unclear && "text-danger")}>
        {unclear ? "Eligibility unclear" : "You can't apply"}
      </span>
      {opening.eligibility_reason && (
        <span className="text-muted">
          {". "}
          {opening.eligibility_reason}
        </span>
      )}
    </p>
  );
}

const TONE: Record<DeadlineWords["tone"], string> = {
  today: "font-semibold text-danger",
  soon: "font-semibold text-warning",
  plain: "font-semibold",
  quiet: "text-muted",
};

export function Deadline({ opening }: { opening: Opening }) {
  const { main, sub, tone } = deadlineWords(opening);
  return (
    <div>
      <p className={TONE[tone]}>{main}</p>
      {sub && <p className="text-muted text-balance">{sub}</p>}
      {opening.dates_expected && opening.dates_source_url && (
        <ExternalLink url={opening.dates_source_url} className="relative z-10">
          See last year’s dates
        </ExternalLink>
      )}
    </div>
  );
}
