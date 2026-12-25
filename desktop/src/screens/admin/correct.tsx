import { type ReactNode, useRef, useState } from "react";
import { Link, useParams } from "react-router";
import { keys, useApi, useChange } from "@/lib/api";
import { bridge } from "@/lib/bridge";
import { useConnection } from "@/lib/connection";
import { CATEGORY_LABELS, TYPE_LABELS, WORK_MODE_LABELS } from "@/lib/format";
import type { CorrectOpening, Opening, OpeningStatus } from "@/lib/types";
import {
  ExternalLink,
  fieldErrors,
  FormError,
  Loaded,
  SAVE_BAR_ROOM,
  SaveBar,
  Section,
  useFocusOnMistake,
  useLeaveWarning,
} from "@/screens/settings/parts";
import { Checkbox, SelectField, TextArea, TextField, useToast } from "@/ui";
import { type CorrectionForm, type FieldName, toCorrection, toCorrectionForm } from "./correction";

const STATUS: Record<OpeningStatus, string> = {
  open: "Open",
  upcoming: "Upcoming",
  closed: "Closed",
};
const options = (labels: Record<string, string>) =>
  Object.entries(labels).map(([value, label]) => ({ value, label }));

export function CorrectOpeningPage() {
  const { id = "" } = useParams();
  const opening = useApi<Opening>(keys.openings, `/openings/${encodeURIComponent(id)}`);
  // While another opening loads, the last one is still in `data`. It must not be edited here.
  const current = { ...opening, data: opening.data?.id === id ? opening.data : undefined };
  return (
    <Loaded result={current} what="this opening">
      {(data) => <Correction key={data.id} opening={data} />}
    </Loaded>
  );
}

function Correction({ opening }: { opening: Opening }) {
  const { online } = useConnection();
  const toast = useToast();
  const formRef = useRef<HTMLFormElement>(null);
  // Compared with what was on screen at the start, so a refresh never adds fields to the change.
  const [base, setBase] = useState(opening);
  const [form, setForm] = useState<CorrectionForm>(() => toCorrectionForm(opening));
  const [found, setFound] = useState<Partial<Record<FieldName, string>>>({});

  const save = useChange<CorrectOpening, Opening>(
    (body) => bridge.request("PATCH", `/admin/openings/${opening.id}`, { body }),
    [keys.openings, keys.applications],
  );
  const { body } = toCorrection(base, form);
  const count = Object.keys(body).length;
  const discard = () => {
    setForm(toCorrectionForm(base));
    setFound({});
    save.reset();
  };
  const leaveWarning = useLeaveWarning({
    dirty: count > 0,
    within: `/admin/openings/${opening.id}`,
    onDiscard: discard,
  });

  const sent = fieldErrors(save.error);
  // The server names list items too, such as "eligible_batches.0".
  const errorOf = (name: FieldName) =>
    found[name] ?? Object.entries(sent).find(([field]) => field.split(".")[0] === name)?.[1];
  const set = <K extends FieldName>(name: K, value: CorrectionForm[K]) => {
    setForm((now) => ({ ...now, [name]: value }));
    setFound((now) => ({ ...now, [name]: undefined }));
  };
  const text = (name: Exclude<FieldName, "dates_expected" | "is_unpaid">) => ({
    value: form[name],
    error: errorOf(name),
    onChange: (event: { target: { value: string } }) => set(name, event.target.value),
  });
  const focusMistake = useFocusOnMistake(formRef, !save.isPending);
  const isEvent = form.type === "hackathon" || form.type === "competition";

  return (
    <form
      ref={formRef}
      className={SAVE_BAR_ROOM}
      noValidate
      onSubmit={(event) => {
        event.preventDefault();
        const { errors } = toCorrection(base, form);
        setFound(errors);
        if (Object.keys(errors).length > 0) return focusMistake();
        if (count === 0 || save.isPending) return;
        save.mutate(body, {
          onSuccess: (saved) => {
            setBase(saved);
            setForm(toCorrectionForm(saved));
            toast("Opening corrected");
          },
          onError: focusMistake,
        });
      }}
    >
      <Link
        to="/openings"
        className="text-accent hover:text-accent-strong mb-2 inline-flex min-h-11 items-center underline underline-offset-2"
      >
        Back to openings
      </Link>
      <div>
        <Section
          title={`Correct ${[opening.role, opening.organisation].filter(Boolean).join(" at ")}`}
          intro={
            <p>
              Only the fields you change are saved. They stay as you set them, and later scans do
              not overwrite them.
            </p>
          }
        >
          <p className="break-words">
            Official page: <ExternalLink url={base.official_url} />
          </p>
        </Section>
      </div>
      <fieldset disabled={!online || save.isPending} className="min-w-0">
        <Section title="Opening">
          <TextField label="Organisation" maxLength={200} {...text("organisation")} />
          <TextField label="Role or name" maxLength={200} {...text("role")} />
          <Pair>
            <SelectField label="Type" options={options(TYPE_LABELS)} {...text("type")} />
            <SelectField label="Status" options={options(STATUS)} {...text("status")} />
            <SelectField
              label="Field"
              options={options(CATEGORY_LABELS)}
              {...text("role_category")}
            />
            <SelectField
              label="In person or remote"
              options={options(WORK_MODE_LABELS)}
              {...text("work_mode")}
            />
          </Pair>
          <TextField label="Location" maxLength={200} {...text("location")} />
          <TextField label="Official link" type="url" maxLength={2000} {...text("official_url")} />
          <TextField label="Stipend or pay" maxLength={200} {...text("stipend")} />
          <Checkbox
            label="Unpaid"
            checked={form.is_unpaid}
            onChange={(event) => set("is_unpaid", event.target.checked)}
          />
        </Section>
        <Section
          title="Dates"
          intro={<p>Leave a date empty if the official page does not state it.</p>}
        >
          <Pair>
            <TextField label="Opens on" type="date" {...text("opening_date")} />
            <TextField label="Deadline" type="date" {...text("deadline")} />
          </Pair>
          <TextField
            label="Page that states the dates"
            type="url"
            maxLength={2000}
            {...text("dates_source_url")}
          />
          <Checkbox
            label="These are expected dates"
            hint="From last year’s round, not announced for this one"
            checked={form.dates_expected}
            onChange={(event) => set("dates_expected", event.target.checked)}
          />
        </Section>
        <Section
          title="Eligibility"
          intro={
            <p>
              Leave a field empty if the official page does not state it. The opening then shows as
              unclear.
            </p>
          }
        >
          <TextArea
            label="In the page’s own words"
            rows={3}
            maxLength={5000}
            {...text("eligibility_text")}
          />
          <Pair>
            <TextField
              label="Batch years"
              hint="Such as 2027, 2028"
              {...text("eligible_batches")}
            />
            <TextField label="Semesters" hint="Such as 5, 6" {...text("eligible_semesters")} />
          </Pair>
          <TextField
            label="Branches"
            hint="Full names, with commas between them"
            {...text("eligible_branches")}
          />
          <Pair>
            <TextField label="Lowest CPI" inputMode="decimal" {...text("min_cpi")} />
          </Pair>
        </Section>
        {isEvent && (
          <Section title="Event">
            <Pair>
              <TextField label="Smallest team" inputMode="numeric" {...text("team_size_min")} />
              <TextField label="Largest team" inputMode="numeric" {...text("team_size_max")} />
              <TextField label="Starts on" type="date" {...text("event_start")} />
              <TextField label="Ends on" type="date" {...text("event_end")} />
            </Pair>
            <TextField label="Prize" maxLength={200} {...text("prize")} />
          </Section>
        )}
      </fieldset>
      <div className="flex max-w-2xl flex-col gap-4">
        <FormError
          error={save.error}
          shown={Object.keys(sent).filter((field) => field.split(".")[0] in form)}
        />
      </div>
      {count > 0 && (
        <SaveBar label="Save correction" busy={save.isPending} onDiscard={discard}>
          {count === 1 ? "1 field changed" : `${count} fields changed`}
        </SaveBar>
      )}
      {leaveWarning}
    </form>
  );
}

function Pair({ children }: { children: ReactNode }) {
  return <div className="grid items-start gap-4 @xl:grid-cols-2">{children}</div>;
}
