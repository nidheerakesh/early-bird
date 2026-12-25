import { useState } from "react";
import { flushSync } from "react-dom";
import { Link, useNavigate, useParams } from "react-router";
import { keys, useApi, useChange } from "@/lib/api";
import { bridge } from "@/lib/bridge";
import { useConnection } from "@/lib/connection";
import { formatDay, STATUS_LABELS } from "@/lib/format";
import type { Application, ApplicationDetail } from "@/lib/types";
import { Button, ConfirmDialog, PageHeader, Spinner, TextField, useToast } from "@/ui";
import { type Changes, changes, check, type Draft, edit, toDraft } from "./draft";
import { EmailDraft } from "./EmailDraft";
import { Fields } from "./Fields";
import { describeEvent, newestFirst } from "./history";
import {
  ChangeError,
  ChangeForm,
  ExternalLink,
  Facts,
  fieldErrors,
  LINK,
  LoadError,
  OfflineLine,
} from "./shared";

export function Detail() {
  const { id = "" } = useParams();
  const { online, offlineCopy } = useConnection();
  const navigate = useNavigate();
  const toast = useToast();
  const [gone, setGone] = useState(false);
  const remove = useChange<void>(async () => {
    await bridge.request("DELETE", `/applications/${id}`);
    // Before the lists refresh: asking for this one again would only bring back "not found".
    flushSync(() => setGone(true));
  }, [keys.applications, keys.openings]);
  const details = useApi<ApplicationDetail>(keys.applications, `/applications/${id}`, {
    enabled: !gone,
  });
  const fresh = details.data?.id === id ? details.data : undefined;
  const saved = offlineCopy?.applications.find((application) => application.id === id);

  return (
    <div className="@container max-w-5xl">
      <p className="mb-4">
        <Link to="/applications" className={LINK}>
          Back to applications
        </Link>
      </p>
      {!online && <OfflineLine editing="Changing an application needs a connection." />}
      {fresh ? (
        <Editor
          key={id}
          application={fresh}
          online={online}
          removing={remove.isPending}
          removeError={remove.error}
          onRemove={() =>
            remove.mutate(undefined, {
              onSuccess: () => {
                toast("Application deleted");
                void navigate("/applications", { replace: true });
              },
            })
          }
        />
      ) : !online ? (
        saved ? (
          <ReadOnly application={saved} />
        ) : (
          <p>This application is not in the offline copy. Connect to see it.</p>
        )
      ) : details.isError ? (
        <LoadError
          title="This application could not be loaded"
          error={details.error}
          onRetry={() => void details.refetch()}
        />
      ) : (
        <Spinner label="Loading the application" />
      )}
    </div>
  );
}

function Editor({
  application,
  online,
  removing,
  removeError,
  onRemove,
}: {
  application: ApplicationDetail;
  online: boolean;
  removing: boolean;
  removeError: Error | null;
  onRemove: () => void;
}) {
  const toast = useToast();
  const stored = toDraft(application);
  // Only the edits are kept, so a refresh in the background never overwrites them.
  const [edits, setEdits] = useState<Partial<Draft>>({});
  const [note, setNote] = useState("");
  const [problems, setProblems] = useState<Record<string, string>>({});
  const [dialog, setDialog] = useState<"email" | "delete" | null>(null);
  const save = useChange<Changes, ApplicationDetail>(
    (body) => bridge.request("PATCH", `/applications/${application.id}`, { body }),
    [keys.applications, keys.openings],
  );

  const draft: Draft = { ...stored, ...edits };
  const body = changes(stored, draft);
  const changed = Object.keys(body).length > 0;

  function change(part: Partial<Draft>) {
    const next = edit(draft, part);
    setEdits(
      Object.fromEntries(
        Object.entries(next).filter(([name, value]) => value !== stored[name as keyof Draft]),
      ),
    );
  }

  function discard() {
    setEdits({});
    setNote("");
    setProblems({});
    save.reset();
  }

  function submit() {
    const found = check(draft, stored);
    setProblems(found);
    if (Object.keys(found).length) return;
    if (body.status && note.trim()) body.status_note = note.trim();
    save.mutate(body, {
      onSuccess: () => {
        setEdits({});
        setNote("");
        toast("Changes saved");
      },
    });
  }

  // Offline there is nothing to edit, unless something was typed before the connection dropped.
  if (!online && !changed) return <ReadOnly application={application} />;

  return (
    <>
      <PageHeader
        title={application.role}
        actions={online && <Button onClick={() => setDialog("email")}>Prepare an email</Button>}
      >
        <p>{application.organisation}</p>
      </PageHeader>
      <div className="grid gap-x-12 gap-y-10 @3xl:grid-cols-[minmax(0,1fr)_18rem]">
        <ChangeForm
          onSubmit={submit}
          onCancel={changed && !save.isPending ? discard : undefined}
          cancelLabel="Undo changes"
          submitLabel="Save changes"
          busy={save.isPending}
          disabled={!changed}
          error={save.error}
        >
          <Fields
            draft={draft}
            onChange={change}
            errors={{ ...fieldErrors(save.error), ...problems }}
            currentResume={{ id: application.resume_id, label: application.resume_label }}
          >
            {body.status && (
              <TextField
                label="Note for the history (optional)"
                value={note}
                maxLength={200}
                onChange={(event) => setNote(event.target.value)}
              />
            )}
          </Fields>
        </ChangeForm>
        <aside className="flex flex-col gap-8">
          <History application={application} />
          <Links application={application} />
        </aside>
      </div>
      <div className="border-line mt-12 border-t pt-6">
        <Button kind="danger" disabled={!online} onClick={() => setDialog("delete")}>
          Delete application
        </Button>
      </div>

      <EmailDraft
        application={application}
        open={dialog === "email"}
        onClose={() => setDialog(null)}
      />
      <ConfirmDialog
        open={dialog === "delete"}
        title="Delete this application?"
        confirmLabel="Delete"
        busy={removing}
        onConfirm={onRemove}
        onClose={() => setDialog(null)}
      >
        <p>
          {application.organisation
            ? `${application.role} at ${application.organisation}`
            : application.role}
          , its notes and its history are deleted for good. This can’t be undone.
        </p>
        {removeError && (
          <div className="mt-4">
            <ChangeError error={removeError} />
          </div>
        )}
      </ConfirmDialog>
    </>
  );
}

function History({ application }: { application: ApplicationDetail }) {
  return (
    <section>
      <h2 className="mb-2 text-base font-semibold">History</h2>
      {application.events.length === 0 ? (
        <p className="text-muted">No changes recorded yet.</p>
      ) : (
        <ol className="border-line border-t">
          {newestFirst(application.events).map((event) => (
            <li key={event.id} className="border-line border-b py-3">
              <p>{describeEvent(event)}</p>
              {event.note && <p className="text-muted break-words">{event.note}</p>}
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}

function Links({ application }: { application: Application }) {
  if (!application.link && !application.opening_id) return null;
  return (
    <section className="flex flex-col items-start gap-2">
      <h2 className="text-base font-semibold">Links</h2>
      {application.link && <ExternalLink url={application.link}>Open the page</ExternalLink>}
      {application.opening_id && (
        <Link to={`/openings/${application.opening_id}`} className={LINK}>
          See it in openings
        </Link>
      )}
    </section>
  );
}

function ReadOnly({ application }: { application: Application | ApplicationDetail }) {
  const event = application.kind === "event";
  const day = (value: string | null) => value && formatDay(value);
  return (
    <>
      <PageHeader title={application.role}>
        <p>{application.organisation}</p>
      </PageHeader>
      <div className="grid gap-x-12 gap-y-10 @3xl:grid-cols-[minmax(0,1fr)_18rem]">
        <Facts
          items={[
            ["Status", STATUS_LABELS[application.status]],
            [event ? "Registered on" : "Applied on", day(application.applied_on)],
            ["Deadline", day(application.deadline)],
            ["Resume used", application.resume_label],
            ["Notes", application.notes],
          ]}
        />
        <aside className="flex flex-col gap-8">
          {"events" in application ? (
            <History application={application} />
          ) : (
            <section>
              <h2 className="mb-2 text-base font-semibold">History</h2>
              <p className="text-muted">Connect to see the history.</p>
            </section>
          )}
          <Links application={application} />
        </aside>
      </div>
    </>
  );
}
