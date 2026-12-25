import { useEffect, useState } from "react";
import { ApiError, bridge } from "@/lib/bridge";
import type { PrivacyPolicy } from "@/lib/types";
import { Button, Checkbox, Notice, Spinner, TextField } from "@/ui";
import { Markdown } from "../markdown";
import {
  codeProblem,
  digits,
  emailProblem,
  EntryForm,
  newPasswordProblem,
  useSubmission,
} from "./form";
import { type StepProps, useSignIn } from "./steps";

export function ChooseLogin({
  server,
  login,
  setLogin,
  go,
  problems = {},
}: StepProps & { problems?: Record<string, string> }) {
  const domain = server.allowedEmailDomain;
  const [refused, setRefused] = useState(problems);
  const submission = useSubmission(
    () => {
      setRefused({});
      const isAllowed = login.email.trim().toLowerCase().endsWith(`@${domain.toLowerCase()}`);
      return {
        email:
          emailProblem(login.email) ?? (isAllowed ? undefined : `Use your @${domain} address.`),
        password: newPasswordProblem(login.password),
      };
    },
    async () => go({ name: "accept-policy" }),
  );
  const { fields } = submission;
  return (
    <>
      <EntryForm submission={submission} action="Continue">
        <TextField
          label="College email"
          hint={`Only @${domain} addresses can sign up.`}
          error={refused.email ?? fields.email}
          value={login.email}
          onChange={(event) => setLogin({ ...login, email: event.target.value })}
          type="email"
          name="email"
          autoComplete="username"
          autoFocus
        />
        <TextField
          label="Password"
          hint="10 or more characters. Don't use your college password."
          error={refused.password ?? fields.password}
          value={login.password}
          onChange={(event) => setLogin({ ...login, password: event.target.value })}
          type="password"
          name="password"
          autoComplete="new-password"
        />
      </EntryForm>
      <Button kind="quiet" onClick={() => go({ name: "sign-in" })} className="-ml-4 self-start">
        Sign in instead
      </Button>
    </>
  );
}

export function AcceptPolicy({ login, go }: StepProps) {
  const [policy, setPolicy] = useState<PrivacyPolicy | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const [accepted, setAccepted] = useState(false);

  function load() {
    setFailure(null);
    bridge
      .request<PrivacyPolicy>("GET", "/privacy")
      .then(setPolicy, (error: Error) => setFailure(error.message));
  }
  useEffect(load, []);

  const submission = useSubmission(
    () => ({}),
    async () => {
      if (!accepted) throw new Error("Tick the box to create an account, or go back.");
      try {
        await bridge.request("POST", "/auth/signup", {
          body: {
            email: login.email.trim(),
            password: login.password,
            consent: true,
            consent_version: policy?.version,
          },
        });
      } catch (error) {
        const { email, password } = error instanceof ApiError ? error.fields : {};
        if (!email && !password) {
          // The policy may have changed while it was open, so the current one is shown again.
          if (error instanceof ApiError && error.status === 400) {
            setAccepted(false);
            load();
          }
          throw error;
        }
        // These fields are on the step before.
        return go({ name: "choose-login", problems: (error as ApiError).fields });
      }
      go({ name: "confirm-email" });
    },
  );

  return (
    <>
      <p>This is what the server keeps about you and why. Read it before you agree.</p>
      {failure && (
        <Notice tone="danger" action={<Button onClick={load}>Try again</Button>}>
          <p>{failure}</p>
        </Notice>
      )}
      {!policy && !failure && <Spinner label="Loading the policy" />}
      {policy && (
        <>
          <div
            role="region"
            aria-label="Privacy policy"
            tabIndex={0}
            className="border-line max-h-[45vh] overflow-y-auto rounded border p-4"
          >
            <Markdown text={policy.text} />
          </div>
          <EntryForm submission={submission} action="Create account">
            <Checkbox
              label="I have read the privacy policy and agree to it"
              checked={accepted}
              onChange={(event) => setAccepted(event.target.checked)}
            />
          </EntryForm>
        </>
      )}
      <Button
        kind="quiet"
        onClick={() => go({ name: "choose-login" })}
        className="-ml-4 self-start"
      >
        Back
      </Button>
    </>
  );
}

export function ConfirmEmail({ login, go }: StepProps) {
  const signIn = useSignIn();
  const [code, setCode] = useState("");
  const [sent, setSent] = useState<string | null>(null);
  const email = login.email.trim();

  const submission = useSubmission(
    () => ({ code: codeProblem(code) }),
    async () => {
      const { message } = await bridge.request<{ message: string }>("POST", "/auth/verify-email", {
        body: { email, code },
      });
      try {
        await signIn(login);
      } catch {
        // The code worked and can't be used twice, so the next try starts from the sign-in form.
        go({ name: "sign-in", message });
      }
    },
  );
  const again = useSubmission(
    () => ({}),
    async () => {
      setSent(null);
      await bridge.request("POST", "/auth/resend-code", { body: { email } });
      setCode("");
      setSent("A new code is on its way. Older codes no longer work.");
    },
  );

  return (
    <>
      <p>
        An email is on its way to <strong>{email}</strong>. Enter the 6-digit code in it. It can take
        a minute, and it may be in your spam folder.
      </p>
      {(sent ?? again.message) && (
        <Notice tone={again.message ? "danger" : "accent"}>
          <p>{again.message ?? sent}</p>
        </Notice>
      )}
      <EntryForm submission={submission} action="Confirm">
        <CodeField code={code} setCode={setCode} error={submission.fields.code} />
      </EntryForm>
      <div className="flex flex-wrap gap-2">
        <Button busy={again.busy} onClick={again.submit}>
          Send a new code
        </Button>
        <Button kind="quiet" onClick={() => go({ name: "sign-in" })}>
          Back to sign in
        </Button>
      </div>
    </>
  );
}

export function CodeField({
  code,
  setCode,
  error,
}: {
  code: string;
  setCode: (code: string) => void;
  error?: string;
}) {
  return (
    <TextField
      label="Code"
      error={error}
      value={code}
      onChange={(event) => setCode(digits(event.target.value))}
      name="code"
      inputMode="numeric"
      autoComplete="one-time-code"
      autoFocus
    />
  );
}
