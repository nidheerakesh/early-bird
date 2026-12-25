import { useState } from "react";
import { useApi } from "@/lib/api";
import { APP_NAME } from "@/lib/branding";
import { bridge } from "@/lib/bridge";
import { useConnection } from "@/lib/connection";
import { today } from "@/lib/format";
import type { PrivacyPolicy } from "@/lib/types";
import { Button, useToast } from "@/ui";
import { Markdown } from "./markdown";
import { errorText, Loaded, Section } from "./parts";

export function PrivacyPage() {
  const policy = useApi<PrivacyPolicy>(["privacy"], "/privacy");
  return (
    <>
      <Section title="Export my data">
        <ExportData />
      </Section>
      <Section title="Privacy policy">
        <Loaded result={policy} what="the privacy policy">
          {({ text, version }) => (
            <>
              <p className="text-muted">Version {version}</p>
              <Markdown source={text} />
            </>
          )}
        </Loaded>
      </Section>
    </>
  );
}

function ExportData() {
  const { online, report } = useConnection();
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  return (
    <>
      <p>
        Saves a zip file with everything the server keeps about you: your account, profile, saved
        answers, resumes and applications. Keep it somewhere safe, because it is not encrypted.
      </p>
      <div>
        <Button
          busy={busy}
          disabled={!online}
          onClick={async () => {
            setBusy(true);
            try {
              const name = `${APP_NAME}-export-${today()}.zip`;
              if (await bridge.saveFile("/me/export", name)) toast("Export saved");
            } catch (error) {
              report(error);
              toast(errorText(error), "danger");
            } finally {
              setBusy(false);
            }
          }}
        >
          Export my data
        </Button>
      </div>
    </>
  );
}
