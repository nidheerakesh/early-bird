import { useState } from "react";
import { Link, useSearchParams } from "react-router";
import { keys, useApi, useChange } from "@/lib/api";
import { bridge } from "@/lib/bridge";
import { useConnection } from "@/lib/connection";
import {
  deadlineText,
  EVENT_STATUSES,
  formatDay,
  JOB_STATUSES,
  STATUS_LABELS,
  today,
} from "@/lib/format";
import type { Application, ApplicationDetail, ApplicationStatus } from "@/lib/types";
import { Button, cx, Dialog, Empty, PageHeader, Spinner, TextField, useToast } from "@/ui";
import { AddDialog } from "./AddDialog";
import { AppliedForm } from "./AppliedForm";
import type { Changes } from "./draft";
import { ImportDialog } from "./ImportDialog";
import {
  isSoon,
  LINK,
  LoadError,
  OfflineLine,
  sentStatus,
  statusesFor,
  useDebouncedText,
} from "./shared";

const ALL_STATUSES = [...new Set([...JOB_STATUSES, ...EVENT_STATUSES])];

export function List() {
  const { online, offlineCopy } = useConnection();
  const [params, setParams] = useSearchParams();
  const [dialog, setDialog] = useState<"add" | "import" | null>(null);
  const list = useApi<Application[]>(keys.applications, "/applications");
  const all = online ? list.data : offlineCopy?.applications;

  const status = ALL_STATUSES.find((one) => one === params.get("status")) ?? null;
  const q = params.get("q") ?? "";
  const [text, setText] = useDebouncedText(q, (next) =>
    setParams(address(status, next), { replace: true }),
  );

  const found = (all ?? []).filter((application) =>
    `${application.organisation} ${application.role}`.toLowerCase().includes(q.toLowerCase()),
  );
  const shown = status ? found.filter((application) => application.status === status) : found;

  return (
    <div className="@container max-w-5xl">
      <PageHeader
        title="Applications"
        actions={
          online && (
            <>
              <Button onClick={() => setDialog("import")}>Import CSV</Button>
              <Button kind="primary" onClick={() => setDialog("add")}>
                Add application
              </Button>
            </>
          )
        }
      />
      {!online && <OfflineLine editing="Adding and changing applications need a connection." />}
      {online && list.isError && (
        <div className="mb-4">
          <LoadError
            title={
              all ? "The list could not be refreshed" : "Your applications could not be loaded"
            }
            error={list.error}
            onRetry={() => void list.refetch()}
          />
        </div>
      )}
      {online && list.isPending && (
        <div className="border-line border-t py-12">
          <Spinner label="Loading your applications" />
        </div>
      )}
      {all?.length === 0 && (
        <Empty
          title="No applications yet"
          action={
            <Link to="/openings" className={LINK}>
              Look at the openings
            </Link>
          }
        >
          <p>
            Save an opening or mark it as applied, and it appears here with its status and history.
            You can also add one yourself, or import a list you already keep.
          </p>
        </Empty>
      )}
      {all && all.length > 0 && (
        <>
          <div className="mb-4 max-w-sm">
            <TextField
              label="Search"
              type="search"
              placeholder="Role or organisation"
              value={text}
              onChange={(event) => setText(event.target.value)}
            />
          </div>
          <StatusFilter applications={found} chosen={status} q={q} />
          {shown.length > 0 ? (
            <ul>
              {shown.map((application) => (
                <Row key={application.id} application={application} editable={online} />
              ))}
            </ul>
          ) : (
            <div className="-mt-px">
              <Empty
                title={
                  q
                    ? "No applications match this search"
                    : `No applications with the status ${STATUS_LABELS[status ?? "saved"]}`
                }
                action={
                  <Link to="/applications" className={LINK}>
                    Show all applications
                  </Link>
                }
              />
            </div>
          )}
        </>
      )}
      <AddDialog open={dialog === "add"} onClose={() => setDialog(null)} />
      <ImportDialog open={dialog === "import"} onClose={() => setDialog(null)} />
    </div>
  );
}

function address(status: ApplicationStatus | null, q: string): URLSearchParams {
  const params = new URLSearchParams();
  if (status) params.set("status", status);
  if (q) params.set("q", q);
  return params;
}

/** One link per status in use, with how many there are. */
function StatusFilter({
  applications,
  chosen,
  q,
}: {
  applications: Application[];
  chosen: ApplicationStatus | null;
  q: string;
}) {
  const count = (status: ApplicationStatus) =>
    applications.filter((application) => application.status === status).length;
  const used = ALL_STATUSES.filter((status) => status === chosen || count(status) > 0);
  return (
    <nav aria-label="Filter by status" className="border-line border-b">
      <ul className="flex flex-wrap gap-x-6">
        {[null, ...used].map((status) => (
          <li key={status ?? "all"}>
            <Link
              to={{ pathname: "/applications", search: address(status, q).toString() }}
              replace
              aria-current={status === chosen ? "true" : undefined}
              className={cx(
                "-mb-px flex min-h-11 items-center gap-2 border-b-2 whitespace-nowrap",
                status === chosen
                  ? "border-accent font-semibold"
                  : "text-muted hover:text-ink border-transparent",
              )}
            >
              {status ? STATUS_LABELS[status] : "All"}{" "}
              <span className="text-muted font-normal">
                {status ? count(status) : applications.length}
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}

function Row({ application, editable }: { application: Application; editable: boolean }) {
  const toast = useToast();
  const [asking, setAsking] = useState(false);
  const { id, kind, organisation, role, status } = application;
  const update = useChange<Changes, ApplicationDetail>(
    (body) => bridge.request("PATCH", `/applications/${id}`, { body }),
    [keys.applications, keys.openings],
  );

  function move(next: ApplicationStatus) {
    if (next === status || update.isPending) return;
    update.reset();
    // The date and the resume belong to this step, so ask for them.
    if (status === "saved" && next === sentStatus(kind)) return setAsking(true);
    update.mutate(
      { status: next },
      {
        onSuccess: () => toast(`${role} moved to ${STATUS_LABELS[next]}`),
        onError: (error) => toast(`The status was not changed. ${error.message}`, "danger"),
      },
    );
  }

  return (
    <li className="border-line hover:bg-surface relative grid grid-cols-[minmax(0,1fr)_10rem] grid-rows-[auto_1fr] items-start gap-x-6 gap-y-2 border-b px-2 py-4 @2xl:grid-cols-[minmax(0,1fr)_11rem_10rem] @2xl:grid-rows-none">
      <div className="row-span-2 min-w-0 @2xl:row-span-1">
        <h2 className="text-base font-semibold break-words">
          <Link to={`/applications/${id}`} className="rounded-sm after:absolute after:inset-0">
            {role}
          </Link>
        </h2>
        {organisation && <p className="break-words">{organisation}</p>}
        {kind === "event" && <p className="text-muted">Hackathon or competition</p>}
      </div>
      <When application={application} />
      <div className="relative z-10 col-start-2 @2xl:col-start-3 @2xl:row-start-1">
        {editable ? (
          <select
            aria-label={`Status of ${[role, organisation].filter(Boolean).join(", ")}`}
            aria-busy={update.isPending || undefined}
            value={(update.isPending && update.variables.status) || status}
            onChange={(event) => move(event.target.value as ApplicationStatus)}
            className="border-control bg-bg min-h-11 w-full rounded border px-3"
          >
            {statusesFor(kind).map((one) => (
              <option key={one} value={one}>
                {STATUS_LABELS[one]}
              </option>
            ))}
          </select>
        ) : (
          <p className="font-semibold">{STATUS_LABELS[status]}</p>
        )}
      </div>
      <Dialog
        open={asking}
        title={`${kind === "event" ? "Registered" : "Applied"}: ${role}`}
        onClose={() => setAsking(false)}
      >
        <AppliedForm
          kind={kind}
          current={{ id: application.resume_id, label: application.resume_label }}
          busy={update.isPending}
          error={update.error}
          onCancel={() => setAsking(false)}
          onSubmit={(sent) =>
            update.mutate(
              { status: sentStatus(kind), ...sent },
              {
                onSuccess: () => {
                  setAsking(false);
                  toast(`${role} moved to ${STATUS_LABELS[sentStatus(kind)]}`);
                },
              },
            )
          }
        />
      </Dialog>
    </li>
  );
}

/** Before applying, the deadline matters. After that, the day it was sent. */
function When({ application }: { application: Application }) {
  const { kind, status, deadline, applied_on } = application;
  if (status === "saved") {
    if (!deadline) return <p className="text-muted">No deadline given</p>;
    const soon = isSoon(deadline);
    return (
      <div>
        <p
          className={
            deadline < today()
              ? "text-muted"
              : cx("font-semibold", deadline === today() ? "text-danger" : soon && "text-warning")
          }
        >
          {deadlineText(deadline)}
        </p>
        <p className="text-muted text-balance">
          {soon && deadline !== today() && "Closing soon, "}
          {formatDay(deadline)}
        </p>
      </div>
    );
  }
  return (
    <p className="text-muted">
      {applied_on
        ? `${kind === "event" ? "Registered" : "Applied"} ${formatDay(applied_on)}`
        : "No date given"}
    </p>
  );
}
