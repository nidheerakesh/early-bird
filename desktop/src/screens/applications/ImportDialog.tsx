import { useState } from "react";
import { keys, useChange } from "@/lib/api";
import { bridge } from "@/lib/bridge";
import type { ImportResult } from "@/lib/types";
import { Button, Dialog, TextField } from "@/ui";
import { ChangeError, ChangeForm } from "./shared";

export function ImportDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  return (
    <Dialog open={open} title="Import from a CSV file" onClose={onClose}>
      <ImportForm onClose={onClose} />
    </Dialog>
  );
}

function ImportForm({ onClose }: { onClose: () => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [problem, setProblem] = useState("");
  const template = useChange<void, boolean>(
    () => bridge.saveFile("/applications/import-template", "applications-template.csv"),
    [],
  );
  const send = useChange<File, ImportResult>(
    (chosen) => bridge.upload("/applications/import", chosen),
    [keys.applications, keys.openings],
  );

  if (send.data)
    return (
      <Result
        result={send.data}
        onAgain={() => {
          setFile(null);
          send.reset();
        }}
        onClose={onClose}
      />
    );

  function submit() {
    if (!file) return setProblem("Choose a file first");
    setProblem("");
    send.mutate(file);
  }

  return (
    <ChangeForm
      onSubmit={submit}
      onCancel={onClose}
      submitLabel="Import"
      busy={send.isPending}
      error={send.error}
    >
      <div className="flex flex-col items-start gap-3">
        <p>
          Fill in the template, one application on each row. Importing the same file again adds
          nothing twice.
        </p>
        <Button busy={template.isPending} onClick={() => template.mutate()}>
          Download the template
        </Button>
        <ChangeError error={template.error} />
      </div>
      <TextField
        label="Your CSV file"
        type="file"
        accept=".csv,text/csv"
        className="file:text-accent py-2.5 file:mr-3 file:underline file:underline-offset-4"
        onChange={(event) => {
          setFile(event.target.files?.[0] ?? null);
          setProblem("");
        }}
        error={problem}
      />
    </ChangeForm>
  );
}

const count = (number: number, one: string, many: string) =>
  `${number} ${number === 1 ? one : many}`;

function Result({
  result,
  onAgain,
  onClose,
}: {
  result: ImportResult;
  onAgain: () => void;
  onClose: () => void;
}) {
  const { added, already_there, problems } = result;
  return (
    <div className="flex flex-col gap-6">
      <div role="status">
        <p className="font-semibold">
          {added ? `${count(added, "application", "applications")} added` : "Nothing was added"}
        </p>
        {already_there > 0 && (
          <p>{count(already_there, "row was", "rows were")} already in your applications</p>
        )}
        {problems.length > 0 && (
          <p className="text-danger">
            {count(problems.length, "row was", "rows were")} left out because of a problem
          </p>
        )}
      </div>
      {problems.length > 0 && (
        <div>
          <table className="w-full text-left">
            <thead>
              <tr className="border-line border-b">
                <th className="w-16 py-2 font-semibold">Row</th>
                <th className="py-2 font-semibold">Problem</th>
              </tr>
            </thead>
            <tbody>
              {problems.map(({ row, message }, at) => (
                <tr key={`${row}-${at}`} className="border-line border-b align-top">
                  <td className="py-2">{row}</td>
                  <td className="py-2 break-words">{message}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="text-muted mt-3">
            Correct these rows in your file and import it again. The rows already added are skipped.
          </p>
        </div>
      )}
      <div className="flex justify-end gap-2">
        <Button onClick={onAgain}>Import another file</Button>
        <Button kind="primary" onClick={onClose}>
          Done
        </Button>
      </div>
    </div>
  );
}
