import { useQuery } from "@tanstack/react-query";
import { keys, useApi, useChange } from "@/lib/api";
import { bridge } from "@/lib/bridge";
import { useConnection } from "@/lib/connection";
import { type Theme, useTheme } from "@/lib/theme";
import type { Me } from "@/lib/types";
import { Checkbox } from "@/ui";
import { FormError, Loaded, Section } from "./parts";

const THEMES: { value: Theme; label: string }[] = [
  { value: "system", label: "Same as this computer" },
  { value: "light", label: "Light" },
  { value: "dark", label: "Dark" },
];

export function GeneralPage() {
  const me = useApi<Me>(keys.me, "/me");
  return (
    <>
      <ThemeSection />
      <Section title="Morning email">
        <Loaded result={me} what="this setting">
          {(user) => <MorningEmail me={user} />}
        </Loaded>
      </Section>
      <Section title="Deadline alerts">
        <p>
          This computer shows an alert 3 days and 1 day before the deadline of anything you saved.
          If the app was closed at the time, the alert shows when you next open it.
        </p>
      </Section>
      <ServerSection />
    </>
  );
}

function ThemeSection() {
  const [theme, setTheme] = useTheme();
  return (
    <Section title="Theme">
      <fieldset>
        <legend className="sr-only">Theme</legend>
        {THEMES.map(({ value, label }) => (
          <label key={value} className="flex min-h-11 items-center gap-3">
            <input
              type="radio"
              name="theme"
              value={value}
              checked={theme === value}
              onChange={() => setTheme(value)}
              className="accent-accent size-4"
            />
            {label}
          </label>
        ))}
      </fieldset>
    </Section>
  );
}

function MorningEmail({ me }: { me: Me }) {
  const { online } = useConnection();
  const change = useChange<boolean, Me>(
    (digest_enabled) => bridge.request("PATCH", "/me", { body: { digest_enabled } }),
    [keys.me],
  );
  return (
    <>
      <Checkbox
        label="Email me each morning"
        hint={
          "One email a day, sent after the 7:00 am scan. It lists new openings that match your " +
          "profile, and deadlines coming up. It is off unless you turn it on."
        }
        checked={change.isPending ? change.variables : me.digest_enabled}
        disabled={!online || change.isPending}
        onChange={(event) => change.mutate(event.target.checked)}
      />
      <FormError error={change.error} />
    </>
  );
}

function ServerSection() {
  const server = useQuery({ queryKey: ["server"], queryFn: () => bridge.getServer() });
  return (
    <Section title="Server">
      {server.data ? (
        <>
          <p className="break-words select-text">{server.data.url}</p>
          <p className="text-muted">
            Your account and data are kept on this server. To use another one, sign out first.
          </p>
        </>
      ) : (
        <p className="text-muted">No server address is saved on this computer.</p>
      )}
    </Section>
  );
}
