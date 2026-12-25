import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { CATEGORY_LABELS, TYPE_LABELS, WORK_MODE_LABELS } from "@/lib/format";
import { Button, Checkbox, cx, SelectField, TextField } from "@/ui";
import { useDebouncedText } from "../applications/shared";
import { clearFilters, DEADLINE_WORDS, type Filters, isFiltered, STATUS_WORDS } from "./filters";

export function FilterBar({
  filters,
  onChange,
}: {
  filters: Filters;
  onChange: (change: Partial<Filters>) => void;
}) {
  const [q, setQ] = useDebouncedText(filters.q, (text) => onChange({ q: text }));
  const [location, setLocation] = useDebouncedText(filters.location, (text) =>
    onChange({ location: text }),
  );
  return (
    <search aria-label="Openings" className="mb-4 flex flex-col gap-4">
      <div className="grid grid-cols-2 gap-4 @2xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)_11rem]">
        <div className="col-span-2 @2xl:col-span-1">
          <TextField
            label="Search"
            type="search"
            placeholder="Role or organisation"
            maxLength={100}
            value={q}
            onChange={(event) => setQ(event.target.value)}
          />
        </div>
        <TextField
          label="Location"
          type="search"
          placeholder="Any place"
          maxLength={100}
          value={location}
          onChange={(event) => setLocation(event.target.value)}
        />
        <SelectField
          label="Sort by"
          value={filters.sort}
          onChange={(event) => onChange({ sort: event.target.value as Filters["sort"] })}
          options={[
            { value: "deadline", label: "Deadline" },
            { value: "newest", label: "Newest" },
          ]}
        />
      </div>
      <div className="flex flex-wrap gap-2">
        <FilterMenu
          label="Type"
          labels={TYPE_LABELS}
          chosen={filters.types}
          onChange={(types) => onChange({ types })}
        />
        <FilterMenu
          label="Field"
          labels={CATEGORY_LABELS}
          chosen={filters.fields}
          onChange={(fields) => onChange({ fields })}
        />
        <FilterMenu
          label="Work mode"
          labels={WORK_MODE_LABELS}
          chosen={filters.modes}
          onChange={(modes) => onChange({ modes })}
        />
        <FilterMenu
          single
          label="Deadline"
          labels={DEADLINE_WORDS}
          chosen={filters.within ? [filters.within] : []}
          onChange={([within]) => onChange({ within: within ?? null })}
        />
        <FilterMenu
          label="Status"
          labels={STATUS_WORDS}
          chosen={filters.statuses}
          onChange={(statuses) => onChange({ statuses })}
        />
        {isFiltered(filters) && (
          <Button kind="quiet" onClick={() => onChange(clearFilters(filters))}>
            Clear filters
          </Button>
        )}
      </div>
    </search>
  );
}

/** A button that opens a short list of choices. Escape or a click elsewhere closes it. */
function FilterMenu<T extends string>({
  label,
  labels,
  chosen,
  onChange,
  single = false,
}: {
  label: string;
  labels: Record<T, string>;
  chosen: T[];
  onChange: (chosen: T[]) => void;
  single?: boolean;
}) {
  const id = useId();
  const [open, setOpen] = useState(false);
  const [fromRight, setFromRight] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const panel = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const outside = (event: PointerEvent) => {
      if (!root.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("pointerdown", outside);
    return () => document.removeEventListener("pointerdown", outside);
  }, [open]);

  useLayoutEffect(() => {
    if (!open) setFromRight(false);
    else if ((panel.current?.getBoundingClientRect().right ?? 0) > window.innerWidth - 16)
      setFromRight(true);
  }, [open]);

  const only = chosen[0];
  const summary =
    chosen.length > 1
      ? `${label}: ${chosen.length} chosen`
      : only
        ? `${label}: ${labels[only]}`
        : label;

  return (
    <div
      ref={root}
      className="relative"
      onBlur={(event) => {
        if (event.relatedTarget && !event.currentTarget.contains(event.relatedTarget))
          setOpen(false);
      }}
      onKeyDown={(event) => {
        if (event.key !== "Escape" || !open) return;
        event.stopPropagation();
        setOpen(false);
        root.current?.querySelector("button")?.focus();
      }}
    >
      <Button
        aria-expanded={open}
        aria-controls={open ? id : undefined}
        onClick={() => setOpen(!open)}
        className={cx("px-3", chosen.length > 0 && "bg-accent-soft text-accent-strong")}
      >
        {summary}
        <span aria-hidden className="text-muted">
          {open ? "▴" : "▾"}
        </span>
      </Button>
      {open && (
        <div
          ref={panel}
          id={id}
          role="group"
          aria-label={label}
          className={cx(
            "bg-bg border-control absolute top-full z-20 mt-1 w-56 rounded border px-4 py-2",
            fromRight ? "right-0" : "left-0",
          )}
        >
          {single && (
            <Checkbox
              type="radio"
              name={id}
              label="Any time"
              checked={!chosen.length}
              onChange={() => onChange([])}
            />
          )}
          {(Object.keys(labels) as T[]).map((value) => (
            <Checkbox
              key={value}
              type={single ? "radio" : "checkbox"}
              name={id}
              label={labels[value]}
              checked={chosen.includes(value)}
              onChange={() =>
                onChange(
                  single
                    ? [value]
                    : chosen.includes(value)
                      ? chosen.filter((other) => other !== value)
                      : [...chosen, value],
                )
              }
            />
          ))}
        </div>
      )}
    </div>
  );
}
