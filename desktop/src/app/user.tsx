/** The signed-in user, for every screen inside the shell. */
import { keys, useApi } from "@/lib/api";
import type { Me } from "@/lib/types";
import { useSession } from "./session";

/** Known from the start, also offline. Refresh it by invalidating `keys.me`. */
export function useUser(): Me {
  const { state } = useSession();
  // The answer reaches the session, which hands it to everyone who uses this hook.
  useApi<Me>(keys.me, "/me");
  if (state.step !== "signed-in") throw new Error("useUser works only while signed in");
  return state.user;
}

/** Signs out here and on the server, then returns to the sign-in screen. */
export function useSignOut(): () => Promise<void> {
  return useSession().signOut;
}
