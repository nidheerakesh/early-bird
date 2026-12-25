import { useEffect, useRef, useState } from "react";
import { Outlet, useMatch, useSearchParams } from "react-router";
import { keys, useApi } from "@/lib/api";
import { useConnection } from "@/lib/connection";
import type { Opening, OpeningPage } from "@/lib/types";
import { Button, Checkbox, cx, Empty, PageHeader, Spinner } from "@/ui";
import { LoadError, OfflineLine } from "../applications/shared";
import { FilterBar } from "./FilterBar";
import {
  clearFilters,
  type Filters,
  filterCopy,
  isFiltered,
  readFilters,
  toQuery,
  writeFilters,
} from "./filters";
import { Row, rowId } from "./Row";
import { SuggestSource } from "./SuggestSource";

const PAGE = 50;
/** The most the server sends at once. */
const MOST = 500;

export interface ListContext {
  /** What the list already knows, to show while the details load. */
  find: (id: string) => Opening | undefined;
  search: string;
}

export function List() {
  const { online, offlineCopy } = useConnection();
  const [params, setParams] = useSearchParams();
  const [limits, setLimits] = useState<Record<string, number>>({});
  const [suggesting, setSuggesting] = useState(false);
  const filters = readFilters(params);
  // Showing more belongs to one set of filters, so a new set starts from the top again.
  const search = writeFilters(filters).toString();
  const limit = limits[search] ?? PAGE;

  const list = useApi<OpeningPage>(keys.openings, "/openings", { query: toQuery(filters, limit) });
  const copy = !online && offlineCopy ? filterCopy(offlineCopy.openings, filters) : null;
  const page = online ? list.data : copy && { ...copy, items: copy.items.slice(0, limit) };
  const updating = online && list.isPlaceholderData;

  const change = (part: Partial<Filters>) =>
    setParams(writeFilters({ ...filters, ...part }), { replace: true });

  // Closing the details puts the keyboard back on the row they came from.
  const shown = useMatch("/openings/:id")?.params.id;
  const before = useRef(shown);
  useEffect(() => {
    if (before.current && !shown) document.getElementById(rowId(before.current))?.focus();
    before.current = shown;
  }, [shown]);

  const context: ListContext = {
    search,
    find: (id) =>
      (online ? list.data?.items : offlineCopy?.openings)?.find((opening) => opening.id === id),
  };

  return (
    <div className="@container max-w-5xl">
      <PageHeader
        title="Openings"
        actions={online && <Button onClick={() => setSuggesting(true)}>Suggest a source</Button>}
      />
      {!online && <OfflineLine editing="Saving and marking as applied need a connection." />}
      <FilterBar filters={filters} onChange={change} />

      {online && list.isError && (
        <div className="mb-4">
          <LoadError
            title={page ? "The list could not be refreshed" : "The openings could not be loaded"}
            error={list.error}
            onRetry={() => void list.refetch()}
          />
        </div>
      )}
      {online && list.isPending && (
        <div className="border-line border-t py-12">
          <Spinner label="Loading openings" />
        </div>
      )}

      {page && (
        <>
          <div className="border-line flex flex-wrap items-center justify-between gap-x-6 border-b px-2">
            <p role="status" className="text-muted">
              {updating
                ? "Updating the list"
                : page.total === 1
                  ? "1 opening"
                  : `${page.total} openings`}
            </p>
            <Checkbox
              checked={filters.showAll}
              onChange={(event) => change({ showAll: event.target.checked })}
              label={
                !filters.showAll && page.hidden_ineligible > 0
                  ? `Show all (${page.hidden_ineligible} hidden because you can't apply)`
                  : "Show all, even if you can't apply"
              }
            />
          </div>
          {page.items.length > 0 ? (
            <ul aria-busy={updating} className={cx("transition-opacity", updating && "opacity-60")}>
              {page.items.map((opening) => (
                <Row key={opening.id} opening={opening} search={search} editable={online} />
              ))}
            </ul>
          ) : (
            <div className="-mt-px">
              <NothingHere
                filters={filters}
                hidden={page.hidden_ineligible}
                offline={!online}
                onChange={change}
              />
            </div>
          )}
          {page.total > page.items.length && page.items.length > 0 && (
            <div className="flex flex-wrap items-center gap-4 px-2 py-6">
              {limit < MOST && (
                <Button
                  busy={updating}
                  onClick={() => setLimits({ ...limits, [search]: Math.min(limit + PAGE, MOST) })}
                >
                  Show more
                </Button>
              )}
              <p className="text-muted">
                Showing {page.items.length} of {page.total}.
                {limit >= MOST && " Use the filters to see the rest."}
              </p>
            </div>
          )}
        </>
      )}

      <SuggestSource open={suggesting} onClose={() => setSuggesting(false)} />
      <Outlet context={context} />
    </div>
  );
}

function NothingHere({
  filters,
  hidden,
  offline,
  onChange,
}: {
  filters: Filters;
  hidden: number;
  offline: boolean;
  onChange: (change: Partial<Filters>) => void;
}) {
  if (hidden > 0)
    return (
      <Empty
        title="Nothing here that you can apply to"
        action={<Button onClick={() => onChange({ showAll: true })}>Show all</Button>}
      >
        <p>
          {hidden === 1 ? "1 opening is" : `${hidden} openings are`} hidden because you can’t apply,
          going by the batch, branch, semester and CPI in your profile.
        </p>
      </Empty>
    );
  if (isFiltered(filters))
    return (
      <Empty
        title="No openings match these filters"
        action={<Button onClick={() => onChange(clearFilters(filters))}>Clear filters</Button>}
      >
        <p>
          {offline && filters.statuses.includes("closed")
            ? "Closed openings are not kept in the offline copy."
            : "Try fewer filters, or a shorter search."}
        </p>
      </Empty>
    );
  return (
    <Empty title="No openings yet">
      <p>The server looks for new openings every morning at 7:00. Come back after the next scan.</p>
    </Empty>
  );
}
