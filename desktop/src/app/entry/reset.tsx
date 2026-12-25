import { useState } from "react";
import { bridge } from "@/lib/bridge";
import { Button, TextField } from "@/ui";
import { codeProblem, emailProblem, EntryForm, newPasswordProblem, useSubmission } from "./form";
import { CodeField } from "./sign-up";
import type { StepProps } from "./steps";

export function AskForCode({ login, setLogin, go }: StepProps) {
  const submission = useSubmission(
    () => ({ email: emailProblem(login.email) }),
    async () => {
      await bridge.request("POST", "/auth/forgot-password", {
        body: { email: login.email.trim() },
      });
      setLogin({ email: login.email.trim(), password: "" });
      go({ name: "new-password" });
    },
  );
  return (
    <>
      <EntryForm submission={submission} action="Send a code">
        <TextField
          label="Email"
          hint="The address you sign in with."
          error={submission.fields.email}
          value={login.email}
          onChange={(event) => setLogin({ ...login, email: event.target.value })}
          type="email"
          name="email"
          autoComplete="username"
          autoFocus
        />
      </EntryForm>
      <Button kind="quiet" onClick={() => go({ name: "sign-in" })} className="-ml-4 self-start">
        Back to sign in
      </Button>
    </>
  );
}

export function NewPassword({ login, setLogin, go }: StepProps) {
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");
  const submission = useSubmission(
    () => ({ code: codeProblem(code), new_password: newPasswordProblem(password) }),
    async () => {
      await bridge.request("POST", "/auth/reset-password", {
        body: { email: login.email, code, new_password: password },
      });
      setLogin({ ...login, password: "" });
      go({ name: "sign-in", message: "Your password is changed. Sign in with the new one." });
    },
  );
  return (
    <>
      <p>
        If <strong>{login.email}</strong> has an account, a 6-digit code is on its way there. It may
        be in your spam folder.
      </p>
      <EntryForm submission={submission} action="Change password">
        {/* Tells password managers which account the new password belongs to. */}
        <input type="text" name="email" autoComplete="username" value={login.email} readOnly hidden />
        <CodeField code={code} setCode={setCode} error={submission.fields.code} />
        <TextField
          label="New password"
          hint="10 or more characters. You'll be signed out on other devices."
          error={submission.fields.new_password}
          value={password}
          onChange={(event) => setPassword(event.target.value)}
          type="password"
          name="new-password"
          autoComplete="new-password"
        />
      </EntryForm>
      <Button
        kind="quiet"
        onClick={() => go({ name: "ask-for-code" })}
        className="-ml-4 self-start"
      >
        Send another code
      </Button>
    </>
  );
}
