/** Walks the user through forwarding job alert emails from Gmail, without giving inbox access. */
import { type ReactNode, useEffect, useState } from "react";
import { keys, useApi, useChange } from "@/lib/api";
import { APP_NAME } from "@/lib/branding";
import { bridge } from "@/lib/bridge";
import { useConnection } from "@/lib/connection";
import { formatTime } from "@/lib/format";
import type { Forwarding } from "@/lib/types";
import { Button, ConfirmDialog, Notice, useToast } from "@/ui";
import { CopyText, errorText, ExternalLink, Loaded, Section } from "./parts";

const GMAIL_HELP = "https://support.google.com/mail/answer/10957";
const CHECK_EVERY = 20_000;

/**
 * Text for Gmail's "Has the words" box. A site's mail also includes password resets and sign-in
 * codes, which must not reach a shared mailbox, so their usual subjects are left out.
 */
export function gmailSearch(senders: Forwarding["senders"]): string {
  const domains = [...new Set(senders.flatMap((sender) => sender.domains))];
  if (domains.length === 0) return "";
  return `from:(${domains.join(" OR ")}) -subject:(password OR passcode OR verification OR verify OR OTP OR PIN)`;
}

/** The link arrives in an email, so it is only offered when it leads to Google. */
export function isGoogleLink(url: string | null): url is string {
  if (!url) return false;
  try {
    const { protocol, hostname } = new URL(url);
    return protocol === "https:" && (hostname === "google.com" || hostname.endsWith(".google.com"));
  } catch {
    return false;
  }
}

export function AlertsPage() {
  const forwarding = useApi<Forwarding>(keys.forwarding, "/alerts/forwarding");
  return (
    <>
      <Section
        title="Job alerts"
        intro={
          <>
            <p>
              LinkedIn, Naukri, Internshala, Devpost and Unstop can email you new openings. Forward
              those emails, and {APP_NAME} adds the openings to your list.
            </p>
            <p>
              Only you see these openings. Each email is deleted after it is read. {APP_NAME} gets
              no access to your inbox: it receives only what your Gmail filter forwards.
            </p>
          </>
        }
      />
      <Loaded result={forwarding} what="your forwarding address">
        {(data) =>
          data.available && data.address ? (
            <Guide forwarding={data} address={data.address} refetch={forwarding.refetch} />
          ) : (
            <div className="max-w-2xl">
              <Notice title="Not available on this server">
                <p>
                  This server has no mailbox for job alerts, so there is nothing to set up. The
                  person who runs the server can add one. Everything else works without it.
                </p>
              </Notice>
            </div>
          )
        }
      </Loaded>
    </>
  );
}

function Step({ number, title, children }: { number: number; title: string; children: ReactNode }) {
  return (
    <li className="border-line flex flex-col gap-3 border-t py-6">
      <h3 className="font-semibold">
        {number}. {title}
      </h3>
      {children}
    </li>
  );
}

function Guide({
  forwarding,
  address,
  refetch,
}: {
  forwarding: Forwarding;
  address: string;
  refetch: () => Promise<unknown>;
}) {
  const { online } = useConnection();
  const toast = useToast();
  const [resetting, setResetting] = useState(false);
  const [checking, setChecking] = useState(false);
  // After a reset Gmail has to confirm the new address, even if alerts arrived at the old one.
  const [wasReset, setWasReset] = useState(false);
  const { confirmation_code: code, confirmation_url: url, last_received_at: received } = forwarding;
  const confirmed = code !== null || url !== null;
  const waiting = !received || (wasReset && !confirmed);

  useEffect(() => {
    if (!waiting || !online) return;
    const timer = setInterval(() => void refetch(), CHECK_EVERY);
    return () => clearInterval(timer);
  }, [waiting, online, refetch]);

  const reset = useChange<void, Forwarding>(
    () => bridge.request("POST", "/alerts/forwarding/reset"),
    [keys.forwarding],
  );
  const search = gmailSearch(forwarding.senders);

  return (
    <div className="max-w-2xl">
      <Notice
        tone={waiting ? "neutral" : "accent"}
        title={received ? `Last alert received ${formatTime(received)}` : "No alert received yet"}
      >
        <p>
          {wasReset && waiting
            ? "Your address changed. Add the new one in Gmail, starting at step 2."
            : received
              ? "Forwarding works. The steps below are here if you need them again."
              : "Follow these steps on a computer."}
        </p>
      </Notice>
      <ol className="mt-6">
        <Step number={1} title="Turn on alert emails on each site">
          <p>Do this for the sites you use. You can come back and add others later.</p>
          <ul className="list-disc space-y-2 pl-5">
            <li>
              LinkedIn: open Jobs, search for a role and place, then turn on the job alert on the
              results page. Choose Daily and keep email turned on. You can have up to 20 alerts.
            </li>
            <li>Naukri: create a job alert with your skills, places and experience.</li>
            <li>Internshala: set your preferences, and keep email notifications on.</li>
            <li>Devpost: keep hackathon emails on in your notification settings.</li>
            <li>Unstop: keep emails about new opportunities on in your account settings.</li>
          </ul>
          <p className="text-muted">
            The alerts must go to the Gmail account you use in the next steps. The sites change
            their menus now and then, so the names may differ a little.
          </p>
        </Step>

        <Step number={2} title="Add your forwarding address in Gmail">
          <CopyText label="Your private forwarding address" text={address} />
          <ol className="list-[lower-alpha] space-y-1 pl-5">
            <li>
              Open Gmail on a computer. Click Settings, the gear at the top right, then{" "}
              <b className="font-semibold">See all settings</b>.
            </li>
            <li>
              Open the tab <b className="font-semibold">Forwarding and POP/IMAP</b>.
            </li>
            <li>
              Click <b className="font-semibold">Add a forwarding address</b> and paste your
              address.
            </li>
            <li>
              Click <b className="font-semibold">Next</b>, <b className="font-semibold">Proceed</b>,
              then <b className="font-semibold">OK</b>.
            </li>
          </ol>
          <p>
            Leave <b className="font-semibold">Disable forwarding</b> selected on that page.
            Otherwise Gmail forwards all your new mail, not only the alerts.
          </p>
          <p className="text-muted">
            Keep this address to yourself: openings sent to it appear in your list. If a college
            account does not let you add an address, use a personal Gmail account.
          </p>
        </Step>

        <Step number={3} title="Confirm the address">
          <p>Gmail sends a confirmation to the address you added. It shows up here.</p>
          <div aria-live="polite">
            {confirmed ? (
              <div className="flex flex-col gap-3">
                {code && (
                  <>
                    <CopyText label="Confirmation code" text={code} />
                    <p>
                      In Gmail, on the <b className="font-semibold">Forwarding and POP/IMAP</b> tab,
                      enter this code next to your forwarding address and click{" "}
                      <b className="font-semibold">Verify</b>.
                    </p>
                  </>
                )}
                {isGoogleLink(url) && (
                  <p>
                    {code ? "Or open " : "Open "}
                    <ExternalLink url={url}>Gmail’s confirmation page</ExternalLink>, confirm there,
                    then reload Gmail.
                  </p>
                )}
                {!code && !isGoogleLink(url) && (
                  <p>
                    A confirmation arrived but could not be read. In Gmail, send it again from the
                    same tab.
                  </p>
                )}
              </div>
            ) : received && !wasReset ? (
              <p className="text-muted">Done. Alerts are arriving at your address.</p>
            ) : (
              <p className="text-muted">
                {online
                  ? "Nothing yet. This page checks every 20 seconds, and Gmail can take a few minutes."
                  : "Checking starts again once the server can be reached."}
              </p>
            )}
          </div>
          {waiting && (
            <div>
              <Button
                busy={checking}
                disabled={!online}
                onClick={async () => {
                  setChecking(true);
                  await refetch();
                  setChecking(false);
                }}
              >
                Check now
              </Button>
            </div>
          )}
        </Step>

        <Step number={4} title="Forward only the alert emails">
          {search ? (
            <>
              <CopyText label="Search text for the filter" text={search} />
              <ol className="list-[lower-alpha] space-y-1 pl-5">
                <li>
                  In Gmail’s search box, click <b className="font-semibold">Show search options</b>.
                </li>
                <li>
                  Paste the text above into <b className="font-semibold">Has the words</b>. Click{" "}
                  <b className="font-semibold">Search</b> to see which emails match, then click{" "}
                  <b className="font-semibold">Show search options</b> again.
                </li>
                <li>
                  At the bottom, click <b className="font-semibold">Create filter</b>.
                </li>
                <li>
                  Tick <b className="font-semibold">Forward it to</b> and choose your forwarding
                  address.
                </li>
                <li>
                  Click <b className="font-semibold">Create filter</b>.
                </li>
              </ol>
              <p>
                This covers mail from {listed(forwarding.senders.map((sender) => sender.name))}{" "}
                only. It leaves out subjects about passwords and verification codes, but other mail
                from these sites, such as messages, is forwarded too. The server deletes it.
              </p>
            </>
          ) : (
            <p>
              This server does not accept alerts from any site yet. Come back once the person who
              runs it has added one.
            </p>
          )}
          <p className="text-muted">
            Gmail’s own guide:{" "}
            <ExternalLink url={GMAIL_HELP}>Automatically forward messages</ExternalLink>
          </p>
        </Step>

        <Step number={5} title="Wait for the first alert">
          <p>
            {received
              ? `Last alert received ${formatTime(received)}.`
              : "The filter forwards new emails only, so the first openings show up after the next alert arrives. That can take a day."}
          </p>
        </Step>
      </ol>

      <section className="border-line border-t py-6">
        <h3 className="font-semibold">Reset your address</h3>
        <p className="text-muted mt-1 mb-4">
          Do this if someone else learned your address, or if openings you did not ask for turn up.
        </p>
        <Button disabled={!online} onClick={() => setResetting(true)}>
          Reset address
        </Button>
        <ConfirmDialog
          open={resetting}
          title="Reset your forwarding address?"
          confirmLabel="Reset address"
          busy={reset.isPending}
          onClose={() => setResetting(false)}
          onConfirm={() =>
            reset.mutate(undefined, {
              onSuccess: () => {
                setWasReset(true);
                toast("You have a new forwarding address");
              },
              onError: (error) => toast(errorText(error), "danger"),
              onSettled: () => setResetting(false),
            })
          }
        >
          <p>
            Mail to the old address is ignored from now on. You then need to add the new address in
            Gmail, confirm it, and choose it in your filter. Openings already in your list stay.
          </p>
        </ConfirmDialog>
      </section>
    </div>
  );
}

function listed(names: string[]): string {
  return new Intl.ListFormat("en-IN", { type: "conjunction" }).format(names);
}
