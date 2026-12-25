import { useState } from "react";
import { Link, useNavigate, useOutletContext, useParams } from "react-router";
import { keys, useApi } from "@/lib/api";
import { useConnection } from "@/lib/connection";
import { CATEGORY_LABELS, formatDay, formatTime, STATUS_LABELS } from "@/lib/format";
import type { Opening } from "@/lib/types";
import { Button, Dialog, Spinner } from "@/ui";
import { AppliedForm } from "../applications/AppliedForm";
import {
  ChangeError,
  ExternalLink,
  Facts,
  kindOf,
  LINK,
  LoadError,
  sentStatus,
  useSavedUser,
} from "../applications/shared";
import type { ListContext } from "./List";
import { Deadline, EligibilityNote, Labels, useTrack } from "./pieces";
import { eventDays, modeText, teamText } from "./words";

export function Detail() {
  const { id = "" } = useParams();
  const { find, search } = useOutletContext<ListContext>();
  const { online } = useConnection();
  const navigate = useNavigate();
  const details = useApi<Opening>(keys.openings, `/openings/${id}`);
  const fresh = details.data?.id === id ? details.data : undefined;
  const opening = fresh ?? find(id);
  const close = () => void navigate({ pathname: "/openings", search }, { replace: true });

  return (
    <Dialog open wide title={opening?.role ?? "Opening"} onClose={close}>
      {opening ? (
        <Contents opening={opening} online={online} />
      ) : !online ? (
        <p>This opening is not in the offline copy. Connect to see it.</p>
      ) : details.isError ? (
        <LoadError
          title="This opening could not be loaded"
          error={details.error}
          onRetry={() => void details.refetch()}
        />
      ) : (
        <Spinner label="Loading the opening" />
      )}
    </Dialog>
  );
}

function Contents({ opening, online }: { opening: Opening; online: boolean }) {
  const user = useSavedUser();
  return (
    <div className="flex flex-col gap-6">
      <div className="-mt-4 flex flex-col gap-3">
        {opening.organisation && <p className="text-base">{opening.organisation}</p>}
        <div className="flex flex-wrap items-center gap-2">
          <Labels opening={opening} />
        </div>
        <EligibilityNote opening={opening} />
      </div>
      <div className="border-line flex flex-wrap items-start justify-between gap-x-8 gap-y-4 border-t pt-4">
        <Deadline opening={opening} />
        <Tracking key={opening.id} opening={opening} online={online} />
      </div>
      <AllFacts opening={opening} />
      <section className="flex flex-col gap-2">
        <h3 className="font-semibold">Who can apply, in their words</h3>
        <p className="break-words whitespace-pre-line">
          {opening.eligibility_text || (
            <span className="text-muted">No eligibility rules were found.</span>
          )}
        </p>
      </section>
      <section className="flex flex-col gap-2">
        <h3 className="font-semibold">Where this was found</h3>
        <ul className="border-line border-t">
          {opening.sources.map((source) => (
            <li
              key={`${source.source_id} ${source.url}`}
              className="border-line flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1 border-b py-2"
            >
              <span>
                <ExternalLink url={source.url}>{source.source_name}</ExternalLink>
                {source.is_official && <span className="text-muted"> Official</span>}
              </span>
              {source.attribution_label && (
                <span className="text-muted">
                  {source.attribution_url ? (
                    <ExternalLink url={source.attribution_url}>
                      {source.attribution_label}
                    </ExternalLink>
                  ) : (
                    source.attribution_label
                  )}
                </span>
              )}
            </li>
          ))}
        </ul>
        <div className="text-muted flex flex-wrap justify-between gap-x-6 gap-y-2">
          <p>Last checked {formatTime(opening.last_checked_at)}</p>
          {online && user?.role === "admin" && (
            <Link to={`/admin/openings/${opening.id}`} className={LINK}>
              Correct this opening
            </Link>
          )}
        </div>
      </section>
    </div>
  );
}

/** Save, then mark as applied. Once tracked, the application's own page takes over. */
function Tracking({ opening, online }: { opening: Opening; online: boolean }) {
  const track = useTrack();
  const [asking, setAsking] = useState(false);
  const kind = kindOf(opening.type);
  const status = opening.application_status;
  const canMark = !status || status === "saved";
  const officialPage = (
    <ExternalLink url={opening.official_url} className="min-h-11 px-2">
      Open official page
    </ExternalLink>
  );

  if (asking && canMark)
    return (
      <div className="w-full max-w-sm">
        <AppliedForm
          kind={kind}
          busy={track.isPending}
          error={track.error}
          onCancel={() => {
            track.reset();
            setAsking(false);
          }}
          onSubmit={(sent) =>
            track.mutate(
              { opening_id: opening.id, status: sentStatus(kind), ...sent },
              { onSuccess: () => setAsking(false) },
            )
          }
        />
      </div>
    );

  return (
    <div className="flex flex-col items-end gap-3">
      {status && opening.application_id && (
        <p role="status">
          In your applications as {STATUS_LABELS[status]}.{" "}
          <Link to={`/applications/${opening.application_id}`} className={LINK}>
            See application
          </Link>
        </p>
      )}
      <div className="flex flex-wrap items-center justify-end gap-2">
        {officialPage}
        {online && canMark && (
          <Button
            kind={status ? "primary" : "secondary"}
            onClick={() => {
              track.reset();
              setAsking(true);
            }}
          >
            {kind === "event" ? "Mark as registered" : "Mark as applied"}
          </Button>
        )}
        {online && !status && (
          <Button
            kind="primary"
            busy={track.isPending}
            onClick={() => track.mutate({ opening_id: opening.id, status: "saved" })}
          >
            Save
          </Button>
        )}
      </div>
      {!online && canMark && (
        <p className="text-muted">
          {status ? "Marking this as applied" : "Saving this"} needs a connection.
        </p>
      )}
      <ChangeError error={track.error} />
    </div>
  );
}

function AllFacts({ opening }: { opening: Opening }) {
  const event = kindOf(opening.type) === "event";
  const expected = (day: string | null) =>
    day && (opening.dates_expected ? `${formatDay(day)}, last year’s date` : formatDay(day));
  const list = (values: (string | number)[]) => values.join(", ");
  return (
    <Facts
      items={[
        ["Location", opening.location],
        [event ? "Format" : "Work mode", modeText(opening)],
        ...(event
          ? ([
              ["Event dates", eventDays(opening)],
              ["Team size", teamText(opening)],
              ["Prize", opening.prize],
            ] as [string, string][])
          : ([
              ["Field", CATEGORY_LABELS[opening.role_category]],
              ["Stipend or pay", opening.stipend || (opening.is_unpaid && "Unpaid")],
            ] as [string, string][])),
        ["Opens", expected(opening.opening_date)],
        ["Deadline", expected(opening.deadline)],
        ["Batches", list(opening.eligible_batches)],
        ["Branches", list(opening.eligible_branches)],
        ["Semesters", list(opening.eligible_semesters)],
        ["Lowest CPI", opening.min_cpi],
      ]}
    />
  );
}
