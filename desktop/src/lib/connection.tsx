/** Whether the server can be reached, and the offline copy to show when it can't. */
import { useQuery } from "@tanstack/react-query";
import { createContext, type ReactNode, useCallback, useContext, useMemo, useState } from "react";
import { bridge, OfflineError, type OfflineCopy } from "./bridge";

interface Connection {
  /** False after a request could not reach the server. Hide or disable every edit then. */
  online: boolean;
  /** The last synced lists, if there are any. */
  offlineCopy: OfflineCopy | null;
  /** Tries the server again and refreshes the offline copy. */
  retry: () => Promise<void>;
  report: (error: unknown) => void;
}

const Context = createContext<Connection | null>(null);

export function ConnectionProvider({ children }: { children: ReactNode }) {
  const [online, setOnline] = useState(true);
  const copy = useQuery({ queryKey: ["offline-copy"], queryFn: () => bridge.readOffline() });

  const report = useCallback((error: unknown) => {
    if (error instanceof OfflineError) setOnline(false);
  }, []);
  const { refetch } = copy;
  const retry = useCallback(async () => {
    try {
      await bridge.sync();
      setOnline(true);
      await refetch();
    } catch (error) {
      if (error instanceof OfflineError) setOnline(false);
      else throw error;
    }
  }, [refetch]);

  const value = useMemo(
    () => ({ online, offlineCopy: copy.data ?? null, retry, report }),
    [online, copy.data, retry, report],
  );
  return <Context value={value}>{children}</Context>;
}

export function useConnection(): Connection {
  const value = useContext(Context);
  if (!value) throw new Error("useConnection needs a ConnectionProvider above it");
  return value;
}
