/** A form that checks its fields, sends once, and shows what went wrong where it went wrong. */
import { type ReactNode, useEffect, useRef, useState } from "react";
import { ApiError } from "@/lib/bridge";
import { Button, Notice } from "@/ui";

export type Problems = Record<string, string | undefined>;

export interface Submission {
  busy: boolean;
  message: string | null;
  fields: Problems;
  /** The last error, for screens that offer more than its message. */
  error: Error | null;
  submit: () => Promise<void>;
}

/**
 * `check` returns a message for each wrong field, and names every field of the form so that the
 * server's messages find theirs. `send` runs only when there is nothing wrong.
 */
export function useSubmission(check: () => Problems, send: () => Promise<void>): Submission {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Error | null>(null);
  const [fields, setFields] = useState<Problems>({});

  async function submit() {
    if (busy) return;
    const problems = check();
    setError(null);
    setFields(problems);
    if (Object.values(problems).some(Boolean)) return;
    setBusy(true);
    try {
      await send();
    } catch (reason) {
      const failure = reason as Error;
      const known = Object.entries(failure instanceof ApiError ? failure.fields : {}).filter(
        ([name]) => name in problems,
      );
      setFields(Object.fromEntries(known));
      if (known.length === 0) setError(failure);
    } finally {
      setBusy(false);
    }
  }
  return { busy, error, message: error?.message ?? null, fields, submit };
}

export function EntryForm({
  submission,
  action,
  children,
  more,
}: {
  submission: Submission;
  /** The words on the main button. */
  action: string;
  children: ReactNode;
  /** Shown with the error message. */
  more?: ReactNode;
}) {
  const form = useRef<HTMLFormElement>(null);
  const { busy, fields, message, submit } = submission;
  useEffect(() => {
    form.current?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus();
  }, [fields]);
  return (
    <form
      ref={form}
      noValidate
      className="flex flex-col gap-4"
      onSubmit={(event) => {
        event.preventDefault();
        void submit();
      }}
    >
      {message && (
        <Notice tone="danger" action={more}>
          <p>{message}</p>
        </Notice>
      )}
      {children}
      <Button type="submit" kind="primary" busy={busy} className="self-start">
        {action}
      </Button>
    </form>
  );
}

export function emailProblem(email: string): string | undefined {
  if (!email.trim()) return "Enter your email address.";
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) {
    return "This email address isn't complete.";
  }
}

export function newPasswordProblem(password: string): string | undefined {
  if (password.length < 10) return "Use 10 or more characters.";
  if (password.length > 200) return "Use 200 characters or fewer.";
}

export function codeProblem(code: string): string | undefined {
  if (!/^\d{6}$/.test(code)) return "Enter the 6 digits from the email.";
}

/** Codes are often pasted with a space in the middle. */
export function digits(text: string): string {
  return text.replace(/\D/g, "").slice(0, 6);
}
