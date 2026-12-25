import { type FormEvent, useState } from "react";
import { keys, useApi, useChange } from "@/lib/api";
import { bridge } from "@/lib/bridge";
import { useConnection } from "@/lib/connection";
import { formatTime } from "@/lib/format";
import type { Me, SessionOut } from "@/lib/types";
import { Button, ConfirmDialog, Tag, TextField, useToast } from "@/ui";
import { errorText, fieldErrors, FormError, Loaded, Section } from "./parts";

export async function signOut() {
  await bridge.signOut();
  window.location.reload();
}

export function AccountPage() {
  const me = useApi<Me>(keys.me, "/me");
  return (
    <>
      <Section title="Personal email">
        <Loaded result={me} what="your account">
          {(user) => <PersonalEmail me={user} />}
        </Loaded>
      </Section>
      <Section title="Change password">
        <ChangePassword />
      </Section>
      <Section
        title="Signed-in devices"
        intro={
          <p>End any you no longer use or do not recognise. That device has to sign in again.</p>
        }
      >
        <Sessions />
      </Section>
      <Section title="Sign out">
        <SignOut />
      </Section>
    </>
  );
}

function PersonalEmail({ me }: { me: Me }) {
  const { online } = useConnection();
  const toast = useToast();
  const [email, setEmail] = useState("");
  const [code, setCode] = useState("");
  const [step, setStep] = useState<"address" | "code">("address");
  const [removing, setRemoving] = useState(false);

  const add = useChange<string>(
    (address) => bridge.request("POST", "/me/personal-email", { body: { email: address } }),
    [],
  );
  const verify = useChange<string, Me>(
    (digits) => bridge.request("POST", "/me/personal-email/verify", { body: { code: digits } }),
    [keys.me],
  );
  const remove = useChange<void, Me>(
    () => bridge.request("DELETE", "/me/personal-email"),
    [keys.me],
  );

  if (me.personal_email) {
    return (
      <>
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="min-w-0">
            <p className="break-words">{me.personal_email}</p>
            <p className="text-muted">You can sign in with this address or with {me.email}.</p>
          </div>
          <Button disabled={!online} onClick={() => setRemoving(true)}>
            Remove
          </Button>
        </div>
        <ConfirmDialog
          open={removing}
          title="Remove your personal email?"
          confirmLabel="Remove"
          busy={remove.isPending}
          onClose={() => setRemoving(false)}
          onConfirm={() =>
            remove.mutate(undefined, {
              onSuccess: () => {
                setStep("address");
                setEmail("");
                setCode("");
                toast("Personal email removed");
              },
              onError: (error) => toast(errorText(error), "danger"),
              onSettled: () => setRemoving(false),
            })
          }
        >
          <p>
            You will only be able to sign in with {me.email}. If that address stops working, you
            lose access to your account.
          </p>
        </ConfirmDialog>
      </>
    );
  }

  const sendCode = (event?: FormEvent) => {
    event?.preventDefault();
    verify.reset();
    add.mutate(email.trim(), { onSuccess: () => setStep("code") });
  };

  if (step === "address") {
    return (
      <form onSubmit={sendCode}>
        <fieldset disabled={!online} className="flex flex-col items-start gap-4">
          <p className="text-muted">
            Your college email may end after you graduate. Add a personal one to keep signing in to
            this account.
          </p>
          <div className="w-full max-w-md">
            <TextField
              label="Personal email"
              type="email"
              autoComplete="email"
              required
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              error={fieldErrors(add.error).email}
            />
          </div>
          <FormError error={add.error} shown={["email"]} />
          <div className="flex flex-wrap gap-2">
            <Button type="submit" busy={add.isPending}>
              Send code
            </Button>
            <Button kind="quiet" onClick={() => setStep("code")}>
              I already have a code
            </Button>
          </div>
        </fieldset>
      </form>
    );
  }

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        verify.mutate(code.trim(), { onSuccess: () => toast("Personal email added") });
      }}
    >
      <fieldset disabled={!online} className="flex flex-col items-start gap-4">
        <p className="text-muted">
          {email
            ? `Enter the 6-digit code sent to ${email.trim()}.`
            : "Enter the 6-digit code from the email."}
        </p>
        <div className="w-full max-w-md">
          <TextField
            label="Code"
            inputMode="numeric"
            autoComplete="one-time-code"
            autoFocus
            required
            maxLength={6}
            pattern="[0-9]{6}"
            title="6 digits"
            value={code}
            onChange={(event) => setCode(event.target.value.replace(/\D/g, ""))}
            error={fieldErrors(verify.error).code}
          />
        </div>
        <FormError error={verify.error} shown={["code"]} />
        <FormError error={add.error} />
        <div className="flex flex-wrap gap-2">
          <Button type="submit" busy={verify.isPending}>
            Confirm email
          </Button>
          {email && (
            <Button kind="quiet" busy={add.isPending} onClick={() => sendCode()}>
              Send a new code
            </Button>
          )}
          <Button
            kind="quiet"
            onClick={() => {
              add.reset();
              verify.reset();
              setCode("");
              setStep("address");
            }}
          >
            {email ? "Use another address" : "Back"}
          </Button>
        </div>
      </fieldset>
    </form>
  );
}

function ChangePassword() {
  const { online } = useConnection();
  const toast = useToast();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [again, setAgain] = useState("");
  const [mismatch, setMismatch] = useState(false);
  const change = useChange<{ current_password: string; new_password: string }>(
    (body) => bridge.request("POST", "/me/password", { body }),
    [keys.sessions],
  );
  const errors = fieldErrors(change.error);
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        setMismatch(next !== again);
        if (next !== again) return;
        change.mutate(
          { current_password: current, new_password: next },
          {
            onSuccess: () => {
              setCurrent("");
              setNext("");
              setAgain("");
              toast("Password changed");
            },
          },
        );
      }}
    >
      <fieldset disabled={!online} className="flex max-w-md flex-col items-start gap-4 *:w-full">
        <TextField
          label="Current password"
          type="password"
          autoComplete="current-password"
          required
          value={current}
          onChange={(event) => setCurrent(event.target.value)}
          error={errors.current_password}
        />
        <TextField
          label="New password"
          type="password"
          autoComplete="new-password"
          hint="At least 10 characters"
          required
          minLength={10}
          maxLength={200}
          value={next}
          onChange={(event) => setNext(event.target.value)}
          error={errors.new_password}
        />
        <TextField
          label="New password again"
          type="password"
          autoComplete="new-password"
          required
          value={again}
          onChange={(event) => {
            setAgain(event.target.value);
            setMismatch(false);
          }}
          error={mismatch ? "The two new passwords are different" : undefined}
        />
        <FormError error={change.error} shown={["current_password", "new_password"]} />
        <div>
          <Button type="submit" busy={change.isPending}>
            Change password
          </Button>
        </div>
      </fieldset>
    </form>
  );
}

function Sessions() {
  const { online } = useConnection();
  const toast = useToast();
  const sessions = useApi<SessionOut[]>(keys.sessions, "/me/sessions");
  const end = useChange<string>(
    (id) => bridge.request("DELETE", `/me/sessions/${id}`),
    [keys.sessions],
  );
  return (
    <Loaded result={sessions} what="your devices">
      {(all) => (
        <ul className="border-line divide-line divide-y border-y">
          {[...all]
            .sort((a, b) => Number(b.is_current) - Number(a.is_current))
            .map((session) => {
              const kind = session.client === "extension" ? "Browser extension" : "Desktop app";
              const name = session.label || kind;
              return (
                <li key={session.id} className="flex items-center justify-between gap-4 py-2">
                  <div className="min-w-0">
                    <p className="break-words">{name}</p>
                    <p className="text-muted">
                      {name !== kind && `${kind}. `}Last used {formatTime(session.last_used_at)}
                    </p>
                  </div>
                  {session.is_current ? (
                    <Tag>This device</Tag>
                  ) : (
                    <Button
                      aria-label={`End ${name}`}
                      disabled={!online || end.isPending}
                      busy={end.isPending && end.variables === session.id}
                      onClick={() =>
                        end.mutate(session.id, {
                          onSuccess: () => toast(`${name} was signed out`),
                          onError: (error) => toast(errorText(error), "danger"),
                        })
                      }
                    >
                      End
                    </Button>
                  )}
                </li>
              );
            })}
        </ul>
      )}
    </Loaded>
  );
}

function SignOut() {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  return (
    <>
      <p>
        This also deletes the offline copy of your lists from this computer. Your data stays on the
        server.
      </p>
      <div>
        <Button
          busy={busy}
          onClick={() => {
            setBusy(true);
            signOut().catch((error) => {
              setBusy(false);
              toast(errorText(error), "danger");
            });
          }}
        >
          Sign out
        </Button>
      </div>
    </>
  );
}
