import { useEffect, useState } from "react";
import { keys, useApi, useChange } from "@/lib/api";
import { bridge } from "@/lib/bridge";
import { useConnection } from "@/lib/connection";
import { formatDay, formatTime } from "@/lib/format";
import type { ScanRun } from "@/lib/types";
import { errorText, Loaded, Section } from "@/screens/settings/parts";
import { Button, Empty, Tag, useToast } from "@/ui";

type Result = ScanRun["results"][number];

const OUTCOMES: Record<
  Result["outcome"],
  { label: string; tone: "neutral" | "warning" | "danger"; order: number }
> = {
  failed: { label: "Failed", tone: "danger", order: 0 },
  blocked: { label: "Blocked by the site", tone: "danger", order: 1 },
  skipped: { label: "Skipped", tone: "warning", order: 2 },
  ok: { label: "Read", tone: "neutral", order: 3 },
};
const TRIGGERS: Record<ScanRun["trigger"], string> = {
  scheduled: "Morning scan",
  catch_up: "Late morning scan",
  manual: "Started by an admin",
};
const CHECK_EVERY = 10_000;
/** The worker starts a requested scan within a minute, so stop waiting well after that. */
const WAIT_FOR_START = 3 * 60_000;

export function ScansPage() {
  const { online } = useConnection();
  const toast = useToast();
  const [requestedAt, setRequestedAt] = useState<number | null>(null);
  const runs = useApi<ScanRun[]>([...keys.admin, "scan-runs"], "/admin/scan-runs");
  const request = useChange<void, { message: string }>(
    () => bridge.request("POST", "/admin/scan-runs"),
    [[...keys.admin, "scan-runs"]],
  );

  const running = runs.data?.some((run) => !run.finished_at) ?? false;
  const active = online && (running || requestedAt !== null);
  const { refetch } = runs;
  useEffect(() => {
    if (!active) return;
    const timer = setInterval(() => {
      void refetch();
      setRequestedAt((at) => (at !== null && Date.now() - at > WAIT_FOR_START ? null : at));
    }, CHECK_EVERY);
    return () => clearInterval(timer);
  }, [active, refetch]);

  return (
    <Section
      title="Scan history"
      intro={
        <p>
          Every source that is on is read each morning at 7:00. When one fails, its openings stay in
          the list as they were.
        </p>
      }
    >
      <div>
        <Button
          kind="primary"
          disabled={!online || running}
          busy={request.isPending}
          onClick={() =>
            request.mutate(undefined, {
              onSuccess: (answer) => {
                setRequestedAt(Date.now());
                toast(answer.message);
              },
              onError: (error) => toast(errorText(error), "danger"),
            })
          }
        >
          {running ? "Scan running" : "Scan now"}
        </Button>
      </div>
      <Loaded result={runs} what="the scan history">
        {(all) =>
          all.length === 0 ? (
            <Empty title="No scans yet">The first one runs at 7:00 am, or start one now.</Empty>
          ) : (
            <div>
              {all.map((run, at) => (
                <Run key={run.id} run={run} open={at === 0} />
              ))}
            </div>
          )
        }
      </Loaded>
    </Section>
  );
}

function summary(run: ScanRun): string {
  const count = (outcome: Result["outcome"]) =>
    run.results.filter((result) => result.outcome === outcome).length;
  const bad = count("failed") + count("blocked");
  const added = run.results.reduce((sum, result) => sum + result.added, 0);
  return [
    bad > 0 && `${bad} failed`,
    `${count("ok")} read`,
    count("skipped") > 0 && `${count("skipped")} skipped`,
    `${added} new ${added === 1 ? "opening" : "openings"}`,
  ]
    .filter(Boolean)
    .join(", ");
}

function Run({ run, open }: { run: ScanRun; open: boolean }) {
  const results = [...run.results].sort(
    (a, b) =>
      OUTCOMES[a.outcome].order - OUTCOMES[b.outcome].order ||
      a.source_name.localeCompare(b.source_name),
  );
  const failed = results.some(({ outcome }) => outcome === "failed" || outcome === "blocked");
  return (
    <details open={open} className="border-line border-t last:border-b">
      <summary className="min-h-11 cursor-pointer py-3">
        <span className="font-semibold">{formatDay(run.run_date)}</span>{" "}
        <span className={failed ? "text-danger" : "text-muted"}>
          {run.finished_at ? summary(run) : "Running now"}
        </span>
      </summary>
      <p className="text-muted">
        {TRIGGERS[run.trigger]}. Started {formatTime(run.started_at)}
        {run.finished_at && `, finished ${formatTime(run.finished_at)}`}.
      </p>
      {results.length > 0 ? (
        <table className="mt-2 mb-4 w-full text-left">
          <thead className="text-muted">
            <tr className="border-line border-b">
              <th className="py-2 pr-4 font-normal">Source</th>
              <th className="py-2 pr-4 text-right font-normal">New</th>
              <th className="py-2 pr-4 text-right font-normal">Changed</th>
              <th className="py-2 text-right font-normal">Closed</th>
            </tr>
          </thead>
          <tbody>
            {results.map((result) => {
              const { label, tone } = OUTCOMES[result.outcome];
              return (
                <tr
                  key={result.source_name}
                  className="border-line border-b align-top last:border-b-0"
                >
                  <td className="py-2 pr-4">
                    <span className="flex flex-wrap items-center gap-2">
                      {result.source_name}
                      {result.outcome !== "ok" && <Tag tone={tone}>{label}</Tag>}
                    </span>
                    {result.message && <p className="text-muted break-words">{result.message}</p>}
                  </td>
                  <td className="py-2 pr-4 text-right tabular-nums">{result.added}</td>
                  <td className="py-2 pr-4 text-right tabular-nums">{result.updated}</td>
                  <td className="py-2 text-right tabular-nums">{result.closed}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      ) : (
        <p className="text-muted mb-4">
          {run.finished_at ? "No source was due." : "No results yet."}
        </p>
      )}
    </details>
  );
}
