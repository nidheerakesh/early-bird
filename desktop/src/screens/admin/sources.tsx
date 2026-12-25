import { type FormEvent, useRef, useState } from "react";
import { keys, useApi, useChange } from "@/lib/api";
import { bridge } from "@/lib/bridge";
import { useConnection } from "@/lib/connection";
import { formatDay, formatTime, today } from "@/lib/format";
import type { Source } from "@/lib/types";
import {
  errorText,
  ExternalLink,
  fieldErrors,
  FormError,
  Loaded,
  Section,
  useFocusOnMistake,
} from "@/screens/settings/parts";
import {
  Button,
  ConfirmDialog,
  Dialog,
  Empty,
  SelectField,
  Tag,
  TextArea,
  TextField,
  useToast,
} from "@/ui";
import { configText, type EditableKind, isEditable, KIND_FORMS, toConfig } from "./source-config";

const SOURCES = [...keys.admin, "sources"];

export function sourceState(source: Source): "On" | "Off" | "Paused" {
  if (source.paused_reason) return "Paused";
  return source.enabled ? "On" : "Off";
}

/** The newest thing that happened was a failure. */
function isFailing({ last_error, last_error_at, last_success_at }: Source): boolean {
  if (!last_error) return false;
  return (
    !last_error_at || !last_success_at || Date.parse(last_error_at) > Date.parse(last_success_at)
  );
}

export function SourcesPage() {
  const { online } = useConnection();
  const sources = useApi<Source[]>(SOURCES, "/admin/sources");
  const [editing, setEditing] = useState<Source | "new" | null>(null);
  return (
    <>
      <Section
        title="Sources"
        intro={
          <p>
            Where openings come from. Check a site’s terms before you turn its source on. Its
            robots.txt is checked again on every scan, and a site that blocks the page is paused.
          </p>
        }
      >
        <div>
          <Button kind="primary" disabled={!online} onClick={() => setEditing("new")}>
            Add a source
          </Button>
        </div>
        <Loaded result={sources} what="the sources">
          {(all) =>
            all.length === 0 ? (
              <Empty title="No sources yet">Add one to start filling the openings list.</Empty>
            ) : (
              <ul className="border-line divide-line divide-y border-y">
                {[...all]
                  .sort(
                    (a, b) =>
                      Number(needsAttention(b)) - Number(needsAttention(a)) ||
                      a.name.localeCompare(b.name),
                  )
                  .map((source) => (
                    <SourceRow key={source.id} source={source} onEdit={() => setEditing(source)} />
                  ))}
              </ul>
            )
          }
        </Loaded>
      </Section>
      <Dialog
        open={editing !== null}
        title={editing === "new" ? "Add a source" : `Edit ${editing?.name ?? ""}`}
        onClose={() => setEditing(null)}
      >
        <SourceForm source={editing === "new" ? null : editing} onDone={() => setEditing(null)} />
      </Dialog>
    </>
  );
}

const needsAttention = (source: Source) =>
  source.paused_reason !== null || (source.enabled && isFailing(source));

function SourceRow({ source, onEdit }: { source: Source; onEdit: () => void }) {
  const { online } = useConnection();
  const toast = useToast();
  const [confirming, setConfirming] = useState(false);
  const update = useChange<boolean, Source>(
    (enabled) => bridge.request("PATCH", `/admin/sources/${source.id}`, { body: { enabled } }),
    [SOURCES],
  );
  const state = sourceState(source);
  const set = (enabled: boolean) =>
    update.mutate(enabled, {
      onSuccess: () => toast(`${source.name} is ${enabled ? "on" : "off"}`),
      onError: (error) => toast(errorText(error), "danger"),
      onSettled: () => setConfirming(false),
    });
  const facts: [string, string | null][] = [
    ["Last success", source.last_success_at ? formatTime(source.last_success_at) : "Never"],
    [
      "Last error",
      source.last_error &&
        `${source.last_error}${source.last_error_at ? ` (${formatTime(source.last_error_at)})` : ""}`,
    ],
    [
      "robots.txt",
      source.robots_checked_at &&
        `${source.robots_allowed === null ? "Could not be read" : source.robots_allowed ? "Allows the page" : "Does not allow the page"}, checked ${formatTime(source.robots_checked_at)}`,
    ],
    [
      "Terms",
      source.terms_checked_on ? `Checked ${formatDay(source.terms_checked_on)}` : "Not checked yet",
    ],
    ["Terms note", source.terms_note || null],
  ];
  return (
    <li className="py-4">
      <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
        <div className="min-w-48 flex-1">
          <h3 className="flex flex-wrap items-center gap-2 font-semibold break-words">
            {source.name}
            <span className="font-normal">
              <Tag tone={state === "On" ? "accent" : state === "Paused" ? "warning" : "neutral"}>
                {state}
              </Tag>
            </span>
          </h3>
          <p className="break-all">
            <ExternalLink url={source.url} />
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button disabled={!online} aria-label={`Edit ${source.name}`} onClick={onEdit}>
            Edit
          </Button>
          {(!source.enabled || state === "Paused") && (
            <Button
              disabled={!online}
              busy={update.isPending && update.variables}
              aria-label={`Turn on ${source.name}`}
              onClick={() => (source.terms_checked_on ? set(true) : setConfirming(true))}
            >
              Turn on
            </Button>
          )}
          {source.enabled && (
            <Button
              disabled={!online}
              busy={update.isPending && !update.variables}
              aria-label={`Turn off ${source.name}`}
              onClick={() => set(false)}
            >
              Turn off
            </Button>
          )}
        </div>
      </div>
      {source.paused_reason && (
        <p className="text-warning mt-1 break-words">Paused: {source.paused_reason}</p>
      )}
      <dl className="mt-2 grid grid-cols-[6.5rem_1fr] gap-x-4">
        {facts.map(
          ([name, value]) =>
            value && (
              <div key={name} className="contents">
                <dt className="text-muted">{name}</dt>
                <dd
                  className={`min-w-0 break-words whitespace-pre-line ${name === "Last error" && isFailing(source) ? "text-danger" : ""}`}
                >
                  {value}
                </dd>
              </div>
            ),
        )}
      </dl>
      <ConfirmDialog
        open={confirming}
        title={`Turn on ${source.name}?`}
        confirmLabel="Turn on anyway"
        busy={update.isPending}
        onClose={() => setConfirming(false)}
        onConfirm={() => set(true)}
      >
        <p>
          No one has recorded a check of this site’s terms. Read them first, then use Edit to note
          the date and what they say.
        </p>
      </ConfirmDialog>
    </li>
  );
}

const KIND_OPTIONS = (Object.keys(KIND_FORMS) as EditableKind[]).map((value) => ({
  value,
  label: KIND_FORMS[value].option,
}));

function SourceForm({ source, onDone }: { source: Source | null; onDone: () => void }) {
  const { online } = useConnection();
  const toast = useToast();
  const [kind, setKind] = useState<EditableKind | null>(
    source ? (isEditable(source.kind) ? source.kind : null) : "greenhouse",
  );
  const [name, setName] = useState(source?.name ?? "");
  const [text, setText] = useState(source && kind ? configText(kind, source.config) : "");
  const [termsOn, setTermsOn] = useState(source?.terms_checked_on ?? "");
  const [note, setNote] = useState(source?.terms_note ?? "");
  const [found, setFound] = useState<Record<string, string>>({});

  const save = useChange<Record<string, unknown>, Source>(
    (body) =>
      source
        ? bridge.request("PATCH", `/admin/sources/${source.id}`, { body })
        : bridge.request("POST", "/admin/sources", { body }),
    [SOURCES],
  );
  const formRef = useRef<HTMLFormElement>(null);
  const focusMistake = useFocusOnMistake(formRef, !save.isPending);
  const errors = { ...fieldErrors(save.error), ...found };
  const configError =
    found.config ?? Object.entries(errors).find(([field]) => field.split(".")[0] === "config")?.[1];

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const problems: Record<string, string> = {};
    if (!name.trim()) problems.name = "Enter a name";
    if (termsOn > today()) problems.terms_checked_on = "This date is in the future";
    let config: Source["config"] | undefined;
    // An unchanged value is not sent, so settings this form cannot show are never disturbed.
    if (kind && (!source || text !== configText(kind, source.config))) {
      try {
        config = toConfig(kind, text, source?.config);
      } catch (error) {
        problems.config = errorText(error);
      }
    }
    setFound(problems);
    if (Object.keys(problems).length > 0) return focusMistake();

    const terms = { terms_checked_on: termsOn || null, terms_note: note };
    const body: Record<string, unknown> = source
      ? {}
      : { name: name.trim(), kind, config, ...terms };
    if (source) {
      if (name.trim() !== source.name) body.name = name.trim();
      if (config) body.config = config;
      if (terms.terms_checked_on !== source.terms_checked_on) {
        body.terms_checked_on = terms.terms_checked_on;
      }
      if (note !== source.terms_note) body.terms_note = note;
      if (Object.keys(body).length === 0) return onDone();
    }
    save.mutate(body, {
      onSuccess: (saved) => {
        toast(
          source
            ? `${saved.name} saved`
            : saved.enabled
              ? `${saved.name} added`
              : `${saved.name} added. Turn it on when you are ready.`,
        );
        onDone();
      },
      onError: focusMistake,
    });
  };

  const settings = kind && KIND_FORMS[kind];
  const field = settings && {
    label: settings.label,
    hint: settings.hint,
    value: text,
    error: configError,
    onChange: (event: { target: { value: string } }) => setText(event.target.value),
  };
  return (
    <form ref={formRef} noValidate className="flex flex-col gap-4" onSubmit={submit}>
      {!source && kind && (
        <SelectField
          label="Kind"
          options={KIND_OPTIONS}
          value={kind}
          onChange={(event) => {
            setKind(event.target.value as EditableKind);
            setText("");
            setFound({});
            save.reset();
          }}
          error={errors.kind}
        />
      )}
      <TextField
        label="Name"
        hint="Shown next to openings from this source"
        maxLength={200}
        value={name}
        onChange={(event) => setName(event.target.value)}
        error={errors.name}
      />
      {field && (settings.many ? <TextArea {...field} /> : <TextField {...field} />)}
      <TextField
        label="Terms checked on"
        hint="The day you read the site’s terms. Leave empty if you have not."
        type="date"
        max={today()}
        value={termsOn}
        onChange={(event) => setTermsOn(event.target.value)}
        error={errors.terms_checked_on}
      />
      <TextArea
        label="Terms note"
        hint="What they say about automated reading"
        rows={3}
        maxLength={5000}
        value={note}
        onChange={(event) => setNote(event.target.value)}
        error={errors.terms_note}
      />
      <FormError
        error={save.error}
        shown={[
          "name",
          "kind",
          "terms_checked_on",
          "terms_note",
          ...Object.keys(errors).filter((name) => name.split(".")[0] === "config"),
        ]}
      />
      <div className="flex justify-end gap-2">
        <Button onClick={onDone}>Cancel</Button>
        <Button type="submit" kind="primary" busy={save.isPending} disabled={!online}>
          {source ? "Save" : "Add source"}
        </Button>
      </div>
    </form>
  );
}
