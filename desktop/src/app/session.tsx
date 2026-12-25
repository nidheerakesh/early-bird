/** Which server, who is signed in, and what happens when that ends. */
import { type QueryKey, useQueryClient } from "@tanstack/react-query";
import {
  createContext,
  type ReactNode,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { keys } from "@/lib/api";
import { ApiError, bridge, type Server } from "@/lib/bridge";
import { SESSION_ENDED } from "@/lib/bridge/tauri";
import type { Me } from "@/lib/types";

export type SessionState =
  | { step: "starting" }
  | { step: "failed"; message: string }
  | { step: "server" }
  | { step: "signed-out"; server: Server; message?: string }
  | { step: "signed-in"; server: Server; user: Me };

interface Session {
  state: SessionState;
  /** Reads what was saved and goes to the right place. Also the retry after a failure. */
  start: () => void;
  /** Leaves the current server's sign-in screens to enter another address. */
  changeServer: () => void;
  useServer: (server: Server) => void;
  enter: (user: Me) => void;
  signOut: () => Promise<void>;
  /** Returns to sign-in if this error means that the sign-in has ended. */
  check: (error: unknown) => void;
}

const Context = createContext<Session | null>(null);

export function SessionProvider({ children }: { children: ReactNode }) {
  const client = useQueryClient();
  const [state, setState] = useState<SessionState>({ step: "starting" });
  const signingOut = useRef(false);

  const leave = useCallback(
    (message?: string) => {
      setState((now) =>
        now.step === "signed-in" ? { step: "signed-out", server: now.server, message } : now,
      );
      client.clear();
    },
    [client],
  );

  const check = useCallback(
    (error: unknown) => {
      // While signing out, late answers say the same thing and need no explanation.
      if (error instanceof ApiError && error.status === 401 && !signingOut.current) {
        leave(error.message);
      }
    },
    [leave],
  );

  const start = useCallback(() => {
    setState({ step: "starting" });
    Promise.all([bridge.getServer(), bridge.getUser()]).then(
      ([server, user]) => {
        if (!server) setState({ step: "server" });
        else if (!user) setState({ step: "signed-out", server });
        else setState({ step: "signed-in", server, user });
      },
      (error: Error) => setState({ step: "failed", message: error.message }),
    );
  }, []);
  useEffect(start, [start]);

  // Every screen's requests go through these two caches or straight through the bridge.
  useEffect(() => {
    const stops = [
      client.getQueryCache().subscribe((event) => {
        if (event.type !== "updated") return;
        if (event.action.type === "error") check(event.action.error);
        if (event.action.type === "success" && isMe(event.query.queryKey)) {
          const user = event.query.state.data as Me;
          setState((now) =>
            now.step === "signed-in" && now.user.id === user.id ? { ...now, user } : now,
          );
        }
      }),
      client.getMutationCache().subscribe((event) => {
        if (event.type === "updated" && event.action.type === "error") check(event.action.error);
      }),
    ];
    const ended = (event: Event) => check((event as CustomEvent).detail);
    window.addEventListener(SESSION_ENDED, ended);
    return () => {
      for (const stop of stops) stop();
      window.removeEventListener(SESSION_ENDED, ended);
    };
  }, [client, check]);

  const value = useMemo<Session>(
    () => ({
      state,
      start,
      check,
      changeServer: () => setState({ step: "server" }),
      useServer: (server) => setState({ step: "signed-out", server }),
      enter: (user) => {
        client.clear();
        window.location.hash = "";
        setState((now) => ("server" in now ? { step: "signed-in", server: now.server, user } : now));
      },
      signOut: async () => {
        signingOut.current = true;
        try {
          await bridge.signOut();
          leave();
        } catch (error) {
          leave((error as Error).message);
        } finally {
          signingOut.current = false;
        }
      },
    }),
    [state, start, check, client, leave],
  );
  return <Context value={value}>{children}</Context>;
}

function isMe(key: QueryKey): boolean {
  return key[0] === keys.me[0] && (key.length === 1 || key[1] === "/me");
}

export function useSession(): Session {
  const value = useContext(Context);
  if (!value) throw new Error("useSession needs a SessionProvider above it");
  return value;
}
