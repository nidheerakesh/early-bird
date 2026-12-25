import { useRef, useState } from "react";
import { keys, useApi, useChange } from "@/lib/api";
import { bridge } from "@/lib/bridge";
import { useConnection } from "@/lib/connection";
import { formatDay, today } from "@/lib/format";
import type { Resume } from "@/lib/types";
import { errorText, fieldErrors, FormError, Loaded, Section } from "@/screens/settings/parts";
import { Button, ConfirmDialog, Dialog, Empty, Tag, TextField, useToast } from "@/ui";

const MAX_BYTES = 5 * 1024 * 1024;
const TYPES = /\.(pdf|docx?)$/i;

function sizeText(bytes: number): string {
  return bytes < 1024 * 1024
    ? `${Math.max(1, Math.round(bytes / 1024))} KB`
    : `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

/** Why a file cannot be uploaded, before sending it. The server checks again. */
export function fileProblem(file: File): string | null {
  if (!TYPES.test(file.name)) return "Choose a PDF or Word file.";
  if (file.size > MAX_BYTES) return `This file is ${sizeText(file.size)}. The limit is 5 MB.`;
  if (file.size === 0) return "This file is empty.";
  return null;
}

export function Resumes() {
  const resumes = useApi<Resume[]>(keys.resumes, "/resumes");
  return (
    <>
      <Section
        title="Resumes"
        intro={
          <p>
            Keep several versions and pick one for each application. The default one is suggested
            first.
          </p>
        }
      >
        <Loaded result={resumes} what="your resumes">
          {(all) =>
            all.length === 0 ? (
              <Empty title="No resumes yet">Upload your first one below.</Empty>
            ) : (
              <ul className="border-line divide-line divide-y border-y">
                {all.map((resume) => (
                  <ResumeRow key={resume.id} resume={resume} />
                ))}
              </ul>
            )
          }
        </Loaded>
      </Section>
      <Section title="Add a resume">
        <Upload />
      </Section>
    </>
  );
}

function ResumeRow({ resume }: { resume: Resume }) {
  const { online, report } = useConnection();
  const toast = useToast();
  const [open, setOpen] = useState<"rename" | "delete" | null>(null);
  const [label, setLabel] = useState("");
  const [saving, setSaving] = useState(false);
  const failed = (error: Error) => toast(errorText(error), "danger");

  const update = useChange<{ label?: string; is_default?: boolean }>(
    (body) => bridge.request("PATCH", `/resumes/${resume.id}`, { body }),
    [keys.resumes],
  );
  const remove = useChange<void>(
    () => bridge.request("DELETE", `/resumes/${resume.id}`),
    [keys.resumes, keys.applications],
  );
  const download = async () => {
    setSaving(true);
    try {
      if (await bridge.saveFile(`/resumes/${resume.id}/file`, resume.filename)) {
        toast("Resume downloaded");
      }
    } catch (error) {
      report(error);
      toast(errorText(error), "danger");
    } finally {
      setSaving(false);
    }
  };
  const named = (action: string) => `${action} ${resume.label}`;

  return (
    <li className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 py-3">
      <div className="min-w-48 flex-1">
        <p className="flex flex-wrap items-center gap-2 break-words">
          {resume.label}
          {resume.is_default && <Tag tone="accent">Default</Tag>}
        </p>
        <p className="text-muted break-all">{resume.filename}</p>
        <p className="text-muted">
          {sizeText(resume.size)}, added {formatDay(today(new Date(resume.created_at)))}
        </p>
      </div>
      <div className="-mx-3 flex flex-wrap">
        {!resume.is_default && (
          <Button
            kind="quiet"
            className="px-3"
            aria-label={named("Make default:")}
            disabled={!online || update.isPending}
            onClick={() =>
              update.mutate(
                { is_default: true },
                { onSuccess: () => toast(`${resume.label} is now the default`), onError: failed },
              )
            }
          >
            Make default
          </Button>
        )}
        <Button
          kind="quiet"
          className="px-3"
          aria-label={named("Rename")}
          disabled={!online}
          onClick={() => {
            update.reset();
            setLabel(resume.label);
            setOpen("rename");
          }}
        >
          Rename
        </Button>
        <Button
          kind="quiet"
          className="px-3"
          aria-label={named("Download")}
          busy={saving}
          disabled={!online}
          onClick={download}
        >
          Download
        </Button>
        <Button
          kind="quiet"
          className="px-3"
          aria-label={named("Delete")}
          disabled={!online}
          onClick={() => setOpen("delete")}
        >
          Delete
        </Button>
      </div>

      <Dialog open={open === "rename"} title="Rename resume" onClose={() => setOpen(null)}>
        <form
          className="flex flex-col gap-4"
          onSubmit={(event) => {
            event.preventDefault();
            if (!label.trim()) return;
            update.mutate(
              { label: label.trim() },
              {
                onSuccess: () => {
                  setOpen(null);
                  toast("Resume renamed");
                },
              },
            );
          }}
        >
          <TextField
            label="Label"
            autoFocus
            required
            maxLength={200}
            value={label}
            onChange={(event) => setLabel(event.target.value)}
            error={fieldErrors(update.error).label}
          />
          <FormError error={update.error} shown={["label"]} />
          <div className="flex justify-end gap-2">
            <Button onClick={() => setOpen(null)}>Cancel</Button>
            <Button type="submit" kind="primary" busy={update.isPending}>
              Save
            </Button>
          </div>
        </form>
      </Dialog>
      <ConfirmDialog
        open={open === "delete"}
        title={`Delete ${resume.label}?`}
        confirmLabel="Delete resume"
        busy={remove.isPending}
        onClose={() => setOpen(null)}
        onConfirm={() =>
          remove.mutate(undefined, {
            onSuccess: () => toast("Resume deleted"),
            onError: failed,
            onSettled: () => setOpen(null),
          })
        }
      >
        <p>
          The file is removed from the server. Applications you sent it with stay, but no longer
          name the resume.
        </p>
      </ConfirmDialog>
    </li>
  );
}

function Upload() {
  const { online } = useConnection();
  const toast = useToast();
  const input = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [label, setLabel] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const upload = useChange<{ file: File; label: string }, Resume>(
    ({ file: chosen, label: name }) => bridge.upload("/resumes", chosen, { label: name }),
    [keys.resumes],
  );
  const errors = fieldErrors(upload.error);
  return (
    <form
      noValidate
      onSubmit={(event) => {
        event.preventDefault();
        const found = file ? fileProblem(file) : "Choose a file first.";
        setProblem(found);
        if (!file || found) return;
        upload.mutate(
          { file, label: label.trim() || file.name.replace(TYPES, "") },
          {
            onSuccess: () => {
              setFile(null);
              setLabel("");
              if (input.current) input.current.value = "";
              toast("Resume uploaded");
            },
          },
        );
      }}
    >
      <fieldset disabled={!online || upload.isPending} className="flex flex-col gap-4">
        <TextField
          label="Label"
          hint="For you only, such as Backend or Research. Empty means the file name."
          maxLength={200}
          value={label}
          onChange={(event) => setLabel(event.target.value)}
          error={errors.label}
        />
        <div>
          <label htmlFor="resume-file" className="font-semibold">
            File
          </label>
          <input
            ref={input}
            id="resume-file"
            type="file"
            accept=".pdf,.doc,.docx"
            aria-describedby="resume-file-hint resume-file-error"
            aria-invalid={problem || errors.file ? true : undefined}
            className="file:border-control file:text-ink text-muted mt-1 block w-full file:mr-3 file:min-h-11 file:rounded file:border file:border-solid file:bg-transparent file:px-4"
            onChange={(event) => {
              const chosen = event.target.files?.[0] ?? null;
              upload.reset();
              setFile(chosen);
              setProblem(chosen && fileProblem(chosen));
            }}
          />
          <p id="resume-file-hint" className="text-muted mt-1">
            PDF or Word, up to 5 MB. It is stored encrypted.
          </p>
          <p id="resume-file-error" role="alert" className="text-danger">
            {problem ?? errors.file}
          </p>
        </div>
        <FormError error={upload.error} shown={["label", "file"]} />
        <div>
          <Button type="submit" busy={upload.isPending}>
            Upload resume
          </Button>
        </div>
      </fieldset>
    </form>
  );
}
