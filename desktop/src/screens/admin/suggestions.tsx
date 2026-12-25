import { keys, useApi, useChange } from "@/lib/api";
import { bridge } from "@/lib/bridge";
import { useConnection } from "@/lib/connection";
import { formatDay, today } from "@/lib/format";
import type { Suggestion } from "@/lib/types";
import { errorText, ExternalLink, Loaded, Section } from "@/screens/settings/parts";
import { Button, Empty, Tag, useToast } from "@/ui";

type Decision = "accepted" | "declined";

export function SuggestionsPage() {
  const { online } = useConnection();
  const toast = useToast();
  const suggestions = useApi<Suggestion[]>(
    [...keys.admin, "suggestions"],
    "/admin/source-suggestions",
  );
  const decide = useChange<{ item: Suggestion; status: Decision }>(
    ({ item, status }) =>
      bridge.request("PATCH", `/admin/source-suggestions/${item.id}`, { body: { status } }),
    [[...keys.admin, "suggestions"]],
  );
  const choose = (item: Suggestion, status: Decision) =>
    decide.mutate(
      { item, status },
      {
        onSuccess: () =>
          toast(
            status === "accepted"
              ? `${item.name} accepted. Add it under Sources.`
              : `${item.name} declined`,
          ),
        onError: (error) => toast(errorText(error), "danger"),
      },
    );

  const row = (item: Suggestion) => (
    <li key={item.id} className="flex flex-wrap items-start justify-between gap-4 py-4">
      <div className="min-w-48 flex-1">
        <p className="font-semibold break-words">{item.name}</p>
        <p className="break-all">
          <ExternalLink url={item.url} />
        </p>
        {item.note && <p className="mt-1 break-words whitespace-pre-line">{item.note}</p>}
        <p className="text-muted">Suggested {formatDay(today(new Date(item.created_at)))}</p>
      </div>
      {item.status === "pending" ? (
        <div className="flex gap-2">
          {(["accepted", "declined"] as const).map((status) => (
            <Button
              key={status}
              disabled={!online || decide.isPending}
              busy={
                decide.isPending &&
                decide.variables.item.id === item.id &&
                decide.variables.status === status
              }
              aria-label={`${status === "accepted" ? "Accept" : "Decline"} ${item.name}`}
              onClick={() => choose(item, status)}
            >
              {status === "accepted" ? "Accept" : "Decline"}
            </Button>
          ))}
        </div>
      ) : (
        <Tag tone={item.status === "accepted" ? "accent" : "neutral"}>
          {item.status === "accepted" ? "Accepted" : "Declined"}
        </Tag>
      )}
    </li>
  );

  return (
    <Loaded result={suggestions} what="the suggestions">
      {(all) => {
        const pending = all.filter((item) => item.status === "pending");
        const decided = all.filter((item) => item.status !== "pending");
        return (
          <>
            <Section
              title="Suggestions"
              intro={
                <p>
                  Websites that users would like to see scanned. Accepting one only records your
                  decision. Check the site’s terms, then add it under Sources. A site that has no
                  Greenhouse or Lever feed needs new code first.
                </p>
              }
            >
              {pending.length > 0 ? (
                <ul className="border-line divide-line divide-y border-y">{pending.map(row)}</ul>
              ) : (
                <Empty title="Nothing to decide">
                  Suggestions that users send from the openings list show up here.
                </Empty>
              )}
            </Section>
            {decided.length > 0 && (
              <Section title="Decided">
                <ul className="border-line divide-line divide-y border-y">{decided.map(row)}</ul>
              </Section>
            )}
          </>
        );
      }}
    </Loaded>
  );
}
