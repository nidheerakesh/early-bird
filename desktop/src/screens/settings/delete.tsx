import { useState } from "react";
import { useChange } from "@/lib/api";
import { bridge } from "@/lib/bridge";
import { useConnection } from "@/lib/connection";
import { Button, Dialog, TextField } from "@/ui";
import { signOut } from "./account";
import { fieldErrors, FormError, Section } from "./parts";

export function DeletePage() {
  const { online } = useConnection();
  const [open, setOpen] = useState(false);
  const [password, setPassword] = useState("");
  const remove = useChange<string>(async (typed) => {
    await bridge.request("POST", "/me/delete", { body: { password: typed } });
    // The account is gone by now, so trouble clearing this computer must not read as a failure.
    await signOut().catch(() => window.location.reload());
  }, []);
  const close = () => {
    setOpen(false);
    setPassword("");
    remove.reset();
  };
  return (
    <Section title="Delete account">
      <p>Deleting your account removes all of this from the server at once:</p>
      <ul className="list-disc space-y-1 pl-5">
        <li>your account, both email addresses and your settings</li>
        <li>your profile and saved answers</li>
        <li>every resume you uploaded</li>
        <li>your applications, with their notes and history</li>
        <li>openings from your forwarded job alerts, and your forwarding address</li>
        <li>every signed-in device, and the offline copy on this computer</li>
      </ul>
      <p>
        This cannot be undone. Encrypted backups of the server still hold a copy for a limited time,
        until they are replaced by newer ones.
      </p>
      <p className="text-muted">
        To keep a copy, export your data first under Privacy and data. If you forward job alerts,
        delete that filter in Gmail too.
      </p>
      <div>
        <Button kind="danger" disabled={!online} onClick={() => setOpen(true)}>
          Delete my account
        </Button>
      </div>
      <Dialog open={open} title="Delete your account?" onClose={close}>
        <form
          className="flex flex-col gap-4"
          onSubmit={(event) => {
            event.preventDefault();
            remove.mutate(password);
          }}
        >
          <p>Everything listed on this page is deleted. Enter your password to confirm.</p>
          <TextField
            label="Password"
            type="password"
            autoComplete="current-password"
            autoFocus
            required
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            error={fieldErrors(remove.error).password}
          />
          <FormError error={remove.error} shown={["password"]} />
          <div className="flex justify-end gap-2">
            <Button onClick={close}>Cancel</Button>
            <Button type="submit" kind="danger" busy={remove.isPending} disabled={!online}>
              Delete everything
            </Button>
          </div>
        </form>
      </Dialog>
    </Section>
  );
}
