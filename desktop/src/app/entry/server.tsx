import { useState } from "react";
import { bridge } from "@/lib/bridge";
import { TextField } from "@/ui";
import { useSession } from "../session";
import { EntryForm, useSubmission } from "./form";
import { EntryLayout } from "./layout";

export function ServerStep() {
  const { useServer: chooseServer } = useSession();
  const [url, setUrl] = useState("");
  const submission = useSubmission(
    () => ({ url: url.trim() ? undefined : "Enter the server's address." }),
    async () => chooseServer(await bridge.setServer(url.trim())),
  );
  // Everything that can go wrong here is about the one field.
  const error = submission.fields.url ?? submission.message ?? undefined;
  return (
    <EntryLayout title="Connect to your server">
      <p>The app gets its openings from one server and keeps your account there.</p>
      <EntryForm submission={{ ...submission, message: null }} action="Continue">
        <TextField
          label="Server address"
          hint="Ask whoever runs your server. It looks like https://tracker.example"
          error={error}
          value={url}
          onChange={(event) => setUrl(event.target.value)}
          type="text"
          inputMode="url"
          autoCapitalize="none"
          spellCheck={false}
          autoFocus
        />
      </EntryForm>
    </EntryLayout>
  );
}
