import { Link } from "react-router";
import { STATUS_LABELS } from "@/lib/format";
import type { Opening } from "@/lib/types";
import { Button, useToast } from "@/ui";
import { ExternalLink, LINK } from "../applications/shared";
import { Deadline, EligibilityNote, Labels, useTrack } from "./pieces";
import { rowFacts } from "./words";

export const rowId = (openingId: string) => `opening-${openingId}`;

/** The name's link covers the row, so a click anywhere opens the details. */
export function Row({
  opening,
  search,
  editable,
}: {
  opening: Opening;
  search: string;
  editable: boolean;
}) {
  const track = useTrack();
  const toast = useToast();
  const facts = rowFacts(opening);
  const labelled = opening.sources.filter((source) => source.attribution_label);
  return (
    <li
      className={
        "border-line hover:bg-surface relative grid grid-cols-[minmax(0,1fr)_9rem] grid-rows-[auto_1fr] gap-x-6 gap-y-2 " +
        "border-b px-2 py-5 @2xl:grid-cols-[minmax(0,1fr)_11rem_6rem] @2xl:grid-rows-none"
      }
    >
      <div className="row-span-2 flex min-w-0 flex-col gap-2 @2xl:row-span-1">
        <div>
          <h2 className="text-base font-semibold break-words">
            <Link
              id={rowId(opening.id)}
              to={{ pathname: `/openings/${opening.id}`, search }}
              className="rounded-sm after:absolute after:inset-0"
            >
              {opening.role}
            </Link>
          </h2>
          {opening.organisation && <p className="break-words">{opening.organisation}</p>}
        </div>
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
          {facts.length > 0 && (
            <p className="text-muted min-w-0 break-words">{facts.join(" · ")}</p>
          )}
          <Labels opening={opening} />
        </div>
        <EligibilityNote opening={opening} />
        {labelled.map((source) => (
          <p key={source.source_id} className="text-muted">
            {source.attribution_url ? (
              <ExternalLink url={source.attribution_url} className="relative z-10">
                {source.attribution_label}
              </ExternalLink>
            ) : (
              source.attribution_label
            )}
          </p>
        ))}
      </div>
      <Deadline opening={opening} />
      <div className="relative z-10 col-start-2 justify-self-start @2xl:col-start-3 @2xl:row-start-1 @2xl:justify-self-end">
        {opening.application_id && opening.application_status ? (
          <Link to={`/applications/${opening.application_id}`} className={LINK}>
            {STATUS_LABELS[opening.application_status]}
            <span className="sr-only">: see your application for {opening.role}</span>
          </Link>
        ) : (
          editable && (
            <Button
              busy={track.isPending}
              aria-label={`Save ${[opening.role, opening.organisation].filter(Boolean).join(", ")}`}
              onClick={() =>
                track.mutate(
                  { opening_id: opening.id, status: "saved" },
                  {
                    onSuccess: () => toast("Saved to your applications"),
                    onError: (error) => toast(error.message, "danger"),
                  },
                )
              }
            >
              Save
            </Button>
          )
        )}
      </div>
    </li>
  );
}
