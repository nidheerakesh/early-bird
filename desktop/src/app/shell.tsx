/** The frame around the main screens: navigation, syncing and deadline alerts. */
import { useCallback, useEffect, useRef, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router";
import { bridge } from "@/lib/bridge";
import { APP_NAME } from "@/lib/branding";
import { useConnection } from "@/lib/connection";
import { Button, cx, Notice } from "@/ui";
import { useDeadlineAlerts } from "./alerts";
import { useSession } from "./session";
import { useUser } from "./user";

const SYNC_EVERY = 30 * 60_000;
/** While offline, so the app notices by itself when the server is back. */
const RETRY_EVERY = 60_000;

const SCREENS = [
  { to: "/openings", label: "Openings" },
  { to: "/applications", label: "Applications" },
  { to: "/profile", label: "Profile" },
  { to: "/settings", label: "Settings" },
];

/**
 * Syncs now, every 30 minutes, and when the connection returns. Returns a number that goes up
 * after every try. Being offline is shown by the screens, which know what still works there.
 */
function useSync(): number {
  const { online, retry } = useConnection();
  const { check } = useSession();
  const running = useRef(false);
  const [round, setRound] = useState(0);

  // In the background a failure stays quiet: the previous copy is still there, with its time.
  const sync = useCallback(() => {
    if (running.current) return;
    running.current = true;
    void retry()
      .catch(check)
      .finally(() => {
        running.current = false;
        setRound((count) => count + 1);
      });
  }, [retry, check]);

  useEffect(sync, [sync]);
  useEffect(() => {
    const timer = setInterval(sync, online ? SYNC_EVERY : RETRY_EVERY);
    window.addEventListener("online", sync);
    return () => {
      clearInterval(timer);
      window.removeEventListener("online", sync);
    };
  }, [sync, online]);

  return round;
}

/** Shown when there was no keyring to put the sign-in in. */
function TemporaryNotice() {
  const [shown, setShown] = useState(false);
  useEffect(() => {
    bridge.getSetting("session.temporary").then(
      (value) => setShown(value !== null),
      () => undefined,
    );
  }, []);
  if (!shown) return null;
  return (
    <div className="mb-6">
      <Notice
        tone="warning"
        title="You'll need to sign in again next time"
        action={
          <Button onClick={() => setShown(false)} className="border-current">
            Close
          </Button>
        }
      >
        <p>
          The app keeps your sign-in in this computer's keyring, and it couldn't use one. Install or
          unlock a keyring, such as GNOME Keyring or KWallet, to stay signed in.
        </p>
      </Notice>
    </div>
  );
}

function Navigation({ isAdmin }: { isAdmin: boolean }) {
  const screens = isAdmin ? [...SCREENS, { to: "/admin", label: "Admin" }] : SCREENS;
  return (
    <nav
      aria-label="Main"
      className="border-line sticky top-0 flex h-screen w-40 shrink-0 flex-col overflow-y-auto border-r py-6 min-[900px]:w-52"
    >
      <p className="px-6 pb-4 font-semibold">{APP_NAME}</p>
      <ul>
        {screens.map(({ to, label }) => (
          <li key={to}>
            <NavLink
              to={to}
              className={({ isActive }) =>
                cx(
                  "flex h-11 items-center border-l-2 px-6 -outline-offset-2 transition-colors",
                  isActive
                    ? "border-accent bg-surface text-ink font-semibold"
                    : "text-muted hover:bg-surface hover:text-ink border-transparent",
                )
              }
            >
              {label}
            </NavLink>
          </li>
        ))}
      </ul>
    </nav>
  );
}

export function Shell() {
  const user = useUser();
  const { offlineCopy } = useConnection();
  const round = useSync();
  useDeadlineAlerts(offlineCopy?.applications, round);

  const main = useRef<HTMLElement>(null);
  const screen = useLocation().pathname.split("/")[1];
  useEffect(() => {
    // In braces because newer engines return a promise here, which React takes for a clean-up.
    window.scrollTo(0, 0);
  }, [screen]);

  return (
    <div className="flex min-h-screen">
      <Button
        className="bg-bg! sr-only focus:not-sr-only focus:fixed! focus:top-2! focus:left-2! focus:z-50 focus:px-4!"
        onClick={() => main.current?.focus()}
      >
        Skip to content
      </Button>
      <Navigation isAdmin={user.role === "admin"} />
      <main ref={main} tabIndex={-1} className="min-w-0 flex-1 p-6 outline-none min-[900px]:p-8">
        <TemporaryNotice />
        <Outlet />
      </main>
    </div>
  );
}
