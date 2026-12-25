/** Everything between choosing a server and being signed in, one step at a time. */
import { useState } from "react";
import { bridge, type Server } from "@/lib/bridge";
import { Button } from "@/ui";
import { useSession } from "../session";
import { EntryLayout } from "./layout";
import { AskForCode, NewPassword } from "./reset";
import { SignIn } from "./sign-in";
import { AcceptPolicy, ChooseLogin, ConfirmEmail } from "./sign-up";

/** What is typed so far, kept so that going back loses nothing. Never saved. */
export interface Login {
  email: string;
  password: string;
}

export type Step =
  | { name: "sign-in"; message?: string }
  | { name: "choose-login"; problems?: Record<string, string> }
  | { name: "accept-policy" }
  | { name: "confirm-email" }
  | { name: "ask-for-code" }
  | { name: "new-password" };

export interface StepProps {
  server: Server;
  login: Login;
  setLogin: (login: Login) => void;
  go: (step: Step) => void;
}

const TITLES: Record<Step["name"], string> = {
  "sign-in": "Sign in",
  "choose-login": "Create your account",
  "accept-policy": "Privacy policy",
  "confirm-email": "Confirm your email",
  "ask-for-code": "Reset your password",
  "new-password": "Choose a new password",
};

export function SignedOutSteps() {
  const { state, changeServer } = useSession();
  const [step, go] = useState<Step>({
    name: "sign-in",
    message: state.step === "signed-out" ? state.message : undefined,
  });
  const [login, setLogin] = useState<Login>({ email: "", password: "" });
  if (state.step !== "signed-out") return null;
  const { server } = state;
  const props: StepProps = { server, login, setLogin, go };
  return (
    <EntryLayout
      // A new step starts at the top, with its first field focused.
      key={step.name}
      title={TITLES[step.name]}
      footer={
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="min-w-0 break-all">{server.url.replace(/^https:\/\//, "")}</span>
          <Button kind="quiet" onClick={changeServer} className="-mr-4">
            Use another server
          </Button>
        </div>
      }
    >
      {step.name === "sign-in" && <SignIn {...props} message={step.message} />}
      {step.name === "choose-login" && <ChooseLogin {...props} problems={step.problems} />}
      {step.name === "accept-policy" && <AcceptPolicy {...props} />}
      {step.name === "confirm-email" && <ConfirmEmail {...props} />}
      {step.name === "ask-for-code" && <AskForCode {...props} />}
      {step.name === "new-password" && <NewPassword {...props} />}
    </EntryLayout>
  );
}

export function useSignIn() {
  const { enter } = useSession();
  return async ({ email, password }: Login) => enter(await bridge.signIn(email.trim(), password));
}
