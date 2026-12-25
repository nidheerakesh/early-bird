/** Small pieces used by both the openings and the applications screens. */
import { useQuery } from "@tanstack/react-query";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { keys, useApi } from "@/lib/api";
import { ApiError, bridge } from "@/lib/bridge";
import { useConnection } from "@/lib/connection";
import { daysUntil, EVENT_STATUSES, formatTime, JOB_STATUSES, today } from "@/lib/format";
import type { ApplicationKind, ApplicationStatus, OpeningType, Resume } from "@/lib/types";
import { Button, cx, Notice, SelectField } from "@/ui";

// --- Kinds ------------------------------------------------------------------

export const kindOf = (type: OpeningType): ApplicationKind =>
  type === "hackathon" || type === "competition" ? "event" : "job";

export const statusesFor = (kind: ApplicationKind): ApplicationStatus[] =>
  kind === "event" ? EVENT_STATUSES : JOB_STATUSES;

/** The first stage after "Saved". */
export const sentStatus = (kind: ApplicationKind): ApplicationStatus =>
  kind === "event" ? "registered" : "applied";

// --- Deadlines --------------------------------------------------------------

/** Deadlines this many days away are called out, as in the morning email. */
const SOON_DAYS = 7;

export function isSoon(day: string, from = today()): boolean {
  const days = daysUntil(day, from);
  return days >= 0 && days <= SOON_DAYS;
}

// --- Links ------------------------------------------------------------------

/**
 * Opens a page in the user's own browser. There is no href on purpose: the address came from
 * outside, and must never load inside the app.
 */
export function ExternalLink({
  url,
  children,
  className,
}: {
  url: string;
  children: ReactNode;
  className?: string;
}) {
  const [failed, setFailed] = useState(false);
  if (!/^https?:\/\//i.test(url)) return <span>{children}</span>;
  return (
    <>
      <button
        type="button"
        role="link"
        title={url}
        className={cx(LINK, "text-left", className)}
        onClick={() => {
          setFailed(false);
          bridge.openLink(url).catch(() => setFailed(true));
        }}
      >
        {children}
      </button>
      {failed && (
        <span role="alert" className="text-danger">
          {" "}
          The link could not be opened.
        </span>
      )}
    </>
  );
}

export const LINK =
  "text-accent hover:text-accent-strong rounded-sm underline underline-offset-4 decoration-1";

// --- Errors and offline -----------------------------------------------------

/** Shown when a list or a record could not be read. */
export function LoadError({
  title,
  error,
  onRetry,
}: {
  title: string;
  error: Error;
  onRetry: () => void;
}) {
  return (
    <Notice tone="danger" title={title} action={<Button onClick={onRetry}>Try again</Button>}>
      <p>{error.message}</p>
    </Notice>
  );
}

/** Shown beside a form whose change was refused. Field errors appear on the fields as well. */
export function ChangeError({ error }: { error: Error | null }) {
  if (!error) return null;
  return (
    <Notice tone="danger">
      <p>{error.message}</p>
    </Notice>
  );
}

export const fieldErrors = (error: Error | null): Record<string, string> =>
  error instanceof ApiError ? error.fields : {};

/** Tries the server again. The reason shows if it answers with something unexpected. */
function useReconnect() {
  const { retry } = useConnection();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  async function reconnect() {
    setBusy(true);
    setProblem("");
    try {
      await retry();
    } catch (error) {
      setProblem((error as Error).message);
    }
    setBusy(false);
  }
  return { reconnect, busy, problem };
}

/** Says how old the offline copy is, and offers to try the server again. */
export function OfflineLine({ editing }: { editing: string }) {
  const { offlineCopy } = useConnection();
  const { reconnect, busy, problem } = useReconnect();
  return (
    <div className="border-line mb-6 flex flex-wrap items-center justify-between gap-x-6 gap-y-2 border-y py-2">
      <p role="status">
        {offlineCopy
          ? `Offline. This is the copy from ${formatTime(offlineCopy.syncedAt)}. ${editing}`
          : `Offline, and no copy is kept on this computer yet. ${editing}`}
        {problem && <span className="text-danger block">{problem}</span>}
      </p>
      <Button kind="quiet" busy={busy} onClick={() => void reconnect()}>
        Try again
      </Button>
    </div>
  );
}

// --- Forms ------------------------------------------------------------------

/**
 * A form that sends one change. If the connection drops, it locks but keeps what was typed, so
 * it can be sent once the server is back.
 */
export function ChangeForm({
  onSubmit,
  onCancel,
  cancelLabel = "Cancel",
  submitLabel,
  busy,
  disabled = false,
  error,
  children,
}: {
  onSubmit: () => void;
  onCancel?: () => void;
  cancelLabel?: string;
  submitLabel: string;
  busy: boolean;
  disabled?: boolean;
  error: Error | null;
  children: ReactNode;
}) {
  const { online } = useConnection();
  const { reconnect, busy: connecting, problem } = useReconnect();
  return (
    <form
      noValidate
      onSubmit={(event) => {
        event.preventDefault();
        if (online && !busy && !disabled) onSubmit();
      }}
      className="flex flex-col gap-4"
    >
      <fieldset disabled={!online} className="flex min-w-0 flex-col gap-4">
        {children}
      </fieldset>
      {online ? (
        <ChangeError error={error} />
      ) : (
        <Notice
          tone="warning"
          title="Offline"
          action={
            <Button busy={connecting} onClick={() => void reconnect()}>
              Try again
            </Button>
          }
        >
          <p>What you entered is still here. Sending it needs a connection.</p>
          {problem && <p>{problem}</p>}
        </Notice>
      )}
      <div className="flex justify-end gap-2">
        {onCancel && <Button onClick={onCancel}>{cancelLabel}</Button>}
        <Button kind="primary" type="submit" busy={busy} disabled={disabled || !online}>
          {submitLabel}
        </Button>
      </div>
    </form>
  );
}

// --- Facts ------------------------------------------------------------------

/** Label and value pairs. A missing value is shown as missing, never guessed. */
export function Facts({ items }: { items: [label: string, value: ReactNode][] }) {
  return (
    <dl className="border-line border-t">
      {items.map(([label, value]) => (
        <div
          key={label}
          className="border-line grid grid-cols-[9rem_minmax(0,1fr)] gap-4 border-b py-2"
        >
          <dt className="text-muted">{label}</dt>
          <dd className="break-words whitespace-pre-line">
            {value || <span className="text-muted">Not given</span>}
          </dd>
        </div>
      ))}
    </dl>
  );
}

// --- Hooks ------------------------------------------------------------------

/** The signed-in user as last known, without asking the server again. */
export function useSavedUser() {
  return useQuery({ queryKey: [...keys.me, "saved"], queryFn: () => bridge.getUser() }).data;
}

/** A text box that reports its value once typing pauses. */
export function useDebouncedText(value: string, commit: (text: string) => void, wait = 300) {
  const [text, setText] = useState(value);
  const sent = useRef(value);
  const latest = useRef(commit);
  useEffect(() => {
    latest.current = commit;
  });
  // The value also changes from outside, as when filters are cleared.
  useEffect(() => {
    if (value !== sent.current) {
      sent.current = value;
      setText(value);
    }
  }, [value]);
  useEffect(() => {
    const next = text.trim();
    if (next === sent.current) return;
    const timer = setTimeout(() => {
      sent.current = next;
      latest.current(next);
    }, wait);
    return () => clearTimeout(timer);
  }, [text, wait]);
  return [text, setText] as const;
}

// --- Resumes ----------------------------------------------------------------

export const useResumes = () => useApi<Resume[]>(keys.resumes, "/resumes");

export function ResumeField({
  value,
  onChange,
  current,
  error,
}: {
  value: string;
  onChange: (id: string) => void;
  /** The resume already on the record, in case it is not in the list. */
  current?: { id: string | null; label: string | null };
  error?: string;
}) {
  const resumes = useResumes();
  const options = (resumes.data ?? []).map((resume) => ({
    value: resume.id,
    label: resume.is_default ? `${resume.label} (default)` : resume.label,
  }));
  if (current?.id && !options.some((option) => option.value === current.id))
    options.unshift({ value: current.id, label: current.label ?? "The resume used before" });
  return (
    <SelectField
      label="Resume used"
      value={value}
      onChange={(event) => onChange(event.target.value)}
      options={[{ value: "", label: "None" }, ...options]}
      error={error}
      hint={
        resumes.isError ? (
          "Your resumes could not be loaded. You can add the resume later."
        ) : resumes.data?.length === 0 ? (
          <>
            You have no resumes yet. Add one in your{" "}
            <Link to="/profile" className={LINK}>
              profile
            </Link>
            .
          </>
        ) : undefined
      }
    />
  );
}
