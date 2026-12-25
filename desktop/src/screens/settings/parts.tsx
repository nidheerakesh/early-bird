/** Small pieces shared by the profile, settings and admin screens. */
import { type ReactNode, type RefObject, useCallback, useEffect, useState } from "react";
import { NavLink, useNavigate } from "react-router";
import { ApiError, bridge } from "@/lib/bridge";
import { useConnection } from "@/lib/connection";
import { Button, ConfirmDialog, cx, Notice, PageHeader, Spinner, useToast } from "@/ui";

export interface Tab {
  to: string;
  label: string;
  /** Said after the label, such as "unsaved". */
  note?: string;
  end?: boolean;
}

/** A page made of sub-pages: the list sits beside them, or above them when there is no room. */
export function TabbedPage({
  title,
  tabs,
  children,
}: {
  title: string;
  tabs: Tab[];
  children: ReactNode;
}) {
  return (
    <div className="@container">
      <PageHeader title={title} />
      <div className="flex flex-col gap-6 @3xl:flex-row @3xl:gap-10">
        <nav
          aria-label={title}
          className="border-line flex flex-wrap gap-x-1 border-b pb-2 @3xl:w-44 @3xl:shrink-0 @3xl:flex-col @3xl:flex-nowrap @3xl:border-b-0 @3xl:pb-0"
        >
          {tabs.map((tab) => (
            <NavLink
              key={tab.to}
              to={tab.to}
              end={tab.end}
              className={({ isActive }) =>
                cx(
                  "hover:bg-surface -ml-3 flex min-h-11 flex-wrap items-center gap-x-2 rounded px-3 @3xl:mr-0",
                  "mr-3",
                  isActive ? "text-accent font-semibold" : "text-muted hover:text-ink",
                )
              }
            >
              {tab.label}
              {tab.note && <span className="text-warning font-normal">{tab.note}</span>}
            </NavLink>
          ))}
        </nav>
        <div className="min-w-0 flex-1">{children}</div>
      </div>
    </div>
  );
}

/** One titled part of a page. Parts after the first are set apart by a hairline. */
export function Section({
  title,
  intro,
  children,
}: {
  title: string;
  intro?: ReactNode;
  children?: ReactNode;
}) {
  return (
    <section className="border-line max-w-2xl border-t py-8 first:border-t-0 first:pt-0">
      <h2 className="text-base font-semibold">{title}</h2>
      {intro && <div className="text-muted mt-1 flex flex-col gap-2">{intro}</div>}
      {children && <div className="mt-4 flex flex-col gap-4">{children}</div>}
    </section>
  );
}

/** Says why the fields are disabled. Shows nothing while the server can be reached. */
export function OfflineNote() {
  const { online } = useConnection();
  if (online) return null;
  return (
    <div className="mb-6 max-w-2xl">
      <Notice tone="warning" title="You are offline" action={<RetryButton />}>
        <p>Changes need a connection to the server.</p>
      </Notice>
    </div>
  );
}

function RetryButton() {
  const { retry } = useConnection();
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  return (
    <Button
      busy={busy}
      onClick={async () => {
        setBusy(true);
        try {
          await retry();
        } catch (error) {
          toast(errorText(error), "danger");
        } finally {
          setBusy(false);
        }
      }}
    >
      Try again
    </Button>
  );
}

/** Shows what was read, or why there is nothing to show yet. */
export function Loaded<T>({
  result,
  what,
  children,
}: {
  result: { data: T | undefined; error: Error | null; refetch: () => unknown; isFetching: boolean };
  /** Used in messages: "your profile", "the users". */
  what: string;
  children: (data: T) => ReactNode;
}) {
  const { online } = useConnection();
  if (result.data !== undefined) return children(result.data);
  if (!online) return <p className="text-muted">Connect to the server to see {what}.</p>;
  if (result.error && !result.isFetching) {
    return (
      <Notice
        tone="danger"
        title={`Could not load ${what}`}
        action={<Button onClick={() => void result.refetch()}>Try again</Button>}
      >
        <p>{errorText(result.error)}</p>
      </Notice>
    );
  }
  return <Spinner label={`Loading ${what}`} />;
}

export function errorText(error: unknown): string {
  return error instanceof Error ? error.message : "Something went wrong. Try again.";
}

/** The messages for single fields that came with an error, if any. */
export function fieldErrors(error: unknown): Record<string, string> {
  return error instanceof ApiError ? error.fields : {};
}

/**
 * Stays in view at the bottom of a form while there is something to save. The form needs the
 * class `SAVE_BAR_ROOM`, so a field reached with the keyboard is never hidden behind the bar.
 */
export function SaveBar({
  label,
  children,
  busy,
  onDiscard,
}: {
  label: string;
  /** What has changed. */
  children: ReactNode;
  busy: boolean;
  onDiscard: () => void;
}) {
  const { online } = useConnection();
  return (
    <div className="bg-bg border-line sticky bottom-0 mt-8 flex max-w-2xl flex-wrap items-center gap-2 border-t py-3">
      <Button type="submit" kind="primary" busy={busy} disabled={!online}>
        {label}
      </Button>
      <Button kind="quiet" disabled={busy} onClick={onDiscard}>
        Discard
      </Button>
      <p role="status" className="text-muted">
        {children}
      </p>
    </div>
  );
}
export const SAVE_BAR_ROOM = "[&_:is(input,select,textarea)]:scroll-mb-32";

/** Shows an error unless its messages already stand next to the fields in `shown`. */
export function FormError({ error, shown = [] }: { error: unknown; shown?: string[] }) {
  if (!error) return null;
  const fields = Object.keys(fieldErrors(error));
  if (fields.length > 0 && fields.every((field) => shown.includes(field))) return null;
  return (
    <Notice tone="danger">
      <p>{errorText(error)}</p>
    </Notice>
  );
}

/**
 * Moves the cursor to the first field with a mistake once it can take it: fields are disabled
 * while saving, and may be on a page that is still opening. Call the result to ask for it.
 */
export function useFocusOnMistake(form: RefObject<HTMLElement | null>, ready: boolean) {
  const [wanted, setWanted] = useState(false);
  useEffect(() => {
    if (!wanted || !ready) return;
    const field = form.current?.querySelector<HTMLElement>("[aria-invalid=true]");
    if (!field) return;
    field.focus();
    setWanted(false);
  });
  return useCallback(() => setWanted(true), []);
}

export const isWebLink = (url: string) => /^https?:\/\/[^\s]+$/i.test(url);

/** Opens in the user's own browser. Text that is not a web address stays plain text. */
export function ExternalLink({ url, children }: { url: string; children?: ReactNode }) {
  const toast = useToast();
  if (!isWebLink(url)) return <span className="break-words">{children ?? url}</span>;
  return (
    <button
      type="button"
      title={url}
      className="text-accent hover:text-accent-strong inline text-left break-words underline underline-offset-2"
      onClick={() => bridge.openLink(url).catch((error) => toast(errorText(error), "danger"))}
    >
      {children ?? url}
    </button>
  );
}

/** Text to paste somewhere else, with a button that copies it. */
export function CopyText({ label, text }: { label: string; text: string }) {
  const [state, setState] = useState<"idle" | "copied" | "failed">("idle");
  useEffect(() => setState("idle"), [text]);
  return (
    <div>
      <p className="font-semibold">{label}</p>
      <div className="mt-1 flex items-start gap-2">
        <code className="border-line bg-surface min-h-11 min-w-0 flex-1 rounded border px-3 py-2.5 font-sans break-words select-all">
          {text}
        </code>
        <Button
          aria-label={`Copy ${label.toLowerCase()}`}
          onClick={async () => {
            try {
              await navigator.clipboard.writeText(text);
              setState("copied");
            } catch {
              setState("failed");
            }
          }}
        >
          {state === "copied" ? "Copied" : "Copy"}
        </Button>
      </div>
      <p role="status" className="text-muted">
        {state === "failed" && "Could not copy. Select the text and copy it yourself."}
        {state === "copied" && <span className="sr-only">Copied</span>}
      </p>
    </div>
  );
}

/**
 * Asks before a link leads away from unsaved changes. `within` is the part of the app where the
 * changes stay safe. Put the returned dialog on the page.
 */
export function useLeaveWarning({
  dirty,
  within,
  onDiscard,
}: {
  dirty: boolean;
  within: string;
  onDiscard: () => void;
}): ReactNode {
  const navigate = useNavigate();
  const [target, setTarget] = useState<string | null>(null);

  useEffect(() => {
    if (!dirty) return;
    // The router offers no way to stop a move with hash addresses, so clicks are caught before
    // it sees them.
    const onClick = (event: MouseEvent) => {
      if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey) return;
      const link = (event.target as Element).closest?.("a[href]");
      const path = link?.getAttribute("href")?.replace(/^#/, "");
      if (!path?.startsWith("/") || path === within || path.startsWith(`${within}/`)) return;
      event.preventDefault();
      event.stopPropagation();
      setTarget(path);
    };
    const onUnload = (event: BeforeUnloadEvent) => event.preventDefault();
    document.addEventListener("click", onClick, true);
    window.addEventListener("beforeunload", onUnload);
    return () => {
      document.removeEventListener("click", onClick, true);
      window.removeEventListener("beforeunload", onUnload);
    };
  }, [dirty, within]);

  const stay = useCallback(() => setTarget(null), []);
  return (
    <ConfirmDialog
      open={target !== null}
      title="Leave without saving?"
      confirmLabel="Leave without saving"
      onClose={stay}
      onConfirm={() => {
        const path = target;
        setTarget(null);
        onDiscard();
        if (path) navigate(path);
      }}
    >
      <p>The changes you made here have not been saved.</p>
    </ConfirmDialog>
  );
}
