import { ApiError } from "@/lib/bridge";
import { Button, Notice, TextField } from "@/ui";
import { emailProblem, EntryForm, useSubmission } from "./form";
import { type StepProps, useSignIn } from "./steps";

export function SignIn({ login, setLogin, go, message }: StepProps & { message?: string }) {
  const signIn = useSignIn();
  const submission = useSubmission(
    () => ({
      email: emailProblem(login.email),
      password: login.password ? undefined : "Enter your password.",
    }),
    () => signIn(login),
  );
  const { error, fields } = submission;
  // The server's way of saying that the password is right but the email isn't confirmed yet.
  const isUnconfirmed = error instanceof ApiError && error.status === 403;
  return (
    <>
      {message && !submission.message && (
        <Notice tone="accent">
          <p>{message}</p>
        </Notice>
      )}
      <EntryForm
        submission={submission}
        action="Sign in"
        more={
          isUnconfirmed && (
            <Button onClick={() => go({ name: "confirm-email" })} className="border-current">
              Enter the code
            </Button>
          )
        }
      >
        <TextField
          label="Email"
          error={fields.email}
          value={login.email}
          onChange={(event) => setLogin({ ...login, email: event.target.value })}
          type="email"
          name="email"
          autoComplete="username"
          autoFocus={!login.email}
        />
        <TextField
          label="Password"
          error={fields.password}
          value={login.password}
          onChange={(event) => setLogin({ ...login, password: event.target.value })}
          type="password"
          name="password"
          autoComplete="current-password"
          autoFocus={!!login.email}
        />
      </EntryForm>
      <div className="flex flex-wrap gap-2">
        <Button onClick={() => go({ name: "choose-login" })}>Create an account</Button>
        <Button kind="quiet" onClick={() => go({ name: "ask-for-code" })}>
          Forgot password
        </Button>
      </div>
    </>
  );
}
