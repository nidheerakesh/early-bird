/** Query keys and the two hooks every screen uses to read and change data. */
import {
  type QueryKey,
  useMutation,
  type UseMutationResult,
  useQuery,
  useQueryClient,
  type UseQueryResult,
} from "@tanstack/react-query";
import { useEffect } from "react";
import { bridge, OfflineError, type Query } from "./bridge";
import { useConnection } from "./connection";

/** Changing something under one of these refreshes every query whose key starts with it. */
export const keys = {
  me: ["me"],
  openings: ["openings"],
  applications: ["applications"],
  profile: ["profile"],
  resumes: ["resumes"],
  forwarding: ["forwarding"],
  sessions: ["sessions"],
  admin: ["admin"],
} as const satisfies Record<string, QueryKey>;

export function useApi<T>(
  key: QueryKey,
  path: string,
  options: { query?: Query; enabled?: boolean } = {},
): UseQueryResult<T, Error> {
  const { online, report } = useConnection();
  const result = useQuery<T, Error>({
    queryKey: [...key, path, options.query ?? {}],
    queryFn: () => bridge.request<T>("GET", path, { query: options.query }),
    enabled: online && (options.enabled ?? true),
    retry: (count, error) => !(error instanceof OfflineError) && count < 1,
    placeholderData: (previous) => previous,
  });
  useEffect(() => report(result.error), [report, result.error]);
  return result;
}

export function useChange<Input, Result = unknown>(
  run: (input: Input) => Promise<Result>,
  refresh: QueryKey[],
): UseMutationResult<Result, Error, Input> {
  const client = useQueryClient();
  const { report } = useConnection();
  return useMutation<Result, Error, Input>({
    mutationFn: run,
    onSuccess: () => Promise.all(refresh.map((queryKey) => client.invalidateQueries({ queryKey }))),
    onError: report,
  });
}
