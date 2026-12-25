import { screen, waitFor, within } from "@testing-library/react";
import { ApiError, OfflineError } from "@/lib/bridge";
import { today } from "@/lib/format";
import type { Application, UpdateApplication } from "@/lib/types";
import { answer, fake, resetBridge, saved, sent } from "./testing/fake-bridge";
import { makeApplication, open, resumes, whereabouts, withHistory } from "./testing/render";

vi.mock("@/lib/bridge", async (original) => ({
  ...(await original<typeof import("@/lib/bridge")>()),
  bridge: (await import("./testing/fake-bridge")).fake,
}));

beforeEach(resetBridge);

const event = {
  id: "e1",
  old_status: "applied" as const,
  new_status: "interview" as const,
  origin: "manual" as const,
  note: "Call from the recruiter",
  at: "2027-01-05T10:40:00Z",
};

/** A server that keeps the applications it is given. */
function keep(...list: Application[]) {
  let kept = list;
  answer("GET /applications", () => kept);
  answer("GET /resumes", () => resumes);
  for (const { id } of list) {
    const find = () => {
      const found = kept.find((application) => application.id === id);
      if (!found) throw new ApiError(404, "This application was not found.");
      return withHistory(found, [event]);
    };
    answer(`GET /applications/${id}`, find);
    answer(`PATCH /applications/${id}`, ({ body }) => {
      kept = kept.map((application) =>
        application.id === id
          ? { ...application, ...(body as UpdateApplication as Partial<Application>) }
          : application,
      );
      return find();
    });
    answer(`DELETE /applications/${id}`, () => {
      kept = kept.filter((application) => application.id !== id);
    });
  }
}

const choices = (select: HTMLElement) =>
  within(select)
    .getAllByRole("option")
    .map((option) => option.textContent);

test("counts by status, and filters by one", async () => {
  keep(
    makeApplication(),
    makeApplication({ id: "a2", role: "Data Intern", status: "saved" }),
    makeApplication({ id: "a3", role: "Old Role", status: "saved" }),
  );
  const user = open("/applications");
  const filter = await screen.findByRole("navigation", { name: "Filter by status" });
  expect(
    within(filter)
      .getAllByRole("link")
      .map((link) => link.textContent),
  ).toEqual(["All 3", "Saved 2", "Applied 1"]);
  await user.click(within(filter).getByRole("link", { name: "Saved 2" }));
  expect(screen.queryByText("Platform Intern")).not.toBeInTheDocument();
  expect(screen.getByText("Data Intern")).toBeInTheDocument();
  expect(whereabouts()).toBe("/applications?status=saved");
  await user.type(screen.getByLabelText("Search"), "nothing like it");
  expect(await screen.findByText("No applications match this search")).toBeInTheDocument();
});

test("each kind has its own statuses", async () => {
  keep(
    makeApplication(),
    makeApplication({ id: "a2", kind: "event", role: "Code Sprint", status: "saved" }),
  );
  open("/applications");
  expect(choices(await screen.findByLabelText(/^Status of Platform Intern/))).toEqual([
    "Saved",
    "Applied",
    "Assessment",
    "Interview",
    "Offer",
    "Rejected",
    "No response",
  ]);
  expect(choices(screen.getByLabelText(/^Status of Code Sprint/))).toEqual([
    "Saved",
    "Registered",
    "Submitted",
    "Shortlisted",
    "Won",
    "Not selected",
  ]);
});

test("the status changes from the row, and a refusal puts it back", async () => {
  keep(makeApplication());
  const user = open("/applications");
  const status = await screen.findByLabelText(/^Status of Platform Intern/);
  await user.selectOptions(status, "interview");
  expect(await screen.findByText("Platform Intern moved to Interview")).toBeInTheDocument();
  expect(sent("PATCH", "/applications/a1")[0]?.body).toEqual({ status: "interview" });

  answer("PATCH /applications/a1", () => {
    throw new ApiError(409, "It was changed elsewhere.");
  });
  await user.selectOptions(status, "offer");
  expect(
    await screen.findByText("The status was not changed. It was changed elsewhere."),
  ).toBeInTheDocument();
  expect(status).toHaveValue("interview");
});

test("moving a saved one to applied asks for the date and resume", async () => {
  keep(makeApplication({ status: "saved", applied_on: null }));
  const user = open("/applications");
  await user.selectOptions(await screen.findByLabelText(/^Status of/), "applied");
  const dialog = await screen.findByRole("dialog", { name: "Applied: Platform Intern" });
  expect(sent("PATCH", "/applications/a1")).toHaveLength(0);
  await waitFor(() => expect(within(dialog).getByLabelText("Resume used")).toHaveValue("r1"));
  await user.click(within(dialog).getByRole("button", { name: "Mark as applied" }));
  await screen.findByText("Platform Intern moved to Applied");
  expect(sent("PATCH", "/applications/a1")[0]?.body).toEqual({
    status: "applied",
    applied_on: today(),
    resume_id: "r1",
  });
});

test("only changed fields are sent, and cleared ones as null", async () => {
  keep(makeApplication({ deadline: "2027-02-01", link: "https://banyan.example" }));
  const user = open("/applications/a1");
  expect(
    await screen.findByText("Moved from Applied to Interview, 5 Jan 2027, 4:10 pm"),
  ).toBeVisible();
  expect(screen.getByText("Call from the recruiter")).toBeInTheDocument();
  const save = screen.getByRole("button", { name: "Save changes" });
  expect(save).toBeDisabled();

  await user.clear(screen.getByLabelText("Deadline"));
  await user.type(screen.getByLabelText("Notes"), "Ask about the team");
  await user.selectOptions(screen.getByLabelText("Status"), "interview");
  await user.type(screen.getByLabelText(/^Note for the history/), "Second round");
  await user.click(save);
  expect(await screen.findByText("Changes saved")).toBeInTheDocument();
  expect(sent("PATCH", "/applications/a1")[0]?.body).toEqual({
    status: "interview",
    status_note: "Second round",
    deadline: null,
    notes: "Ask about the team",
  });
  expect(save).toBeDisabled();
});

test("problems show on their fields, from here and from the server", async () => {
  keep(makeApplication());
  const user = open("/applications/a1");
  await user.clear(await screen.findByLabelText("Role"));
  await user.type(screen.getByLabelText("Link"), "banyan");
  await user.click(screen.getByRole("button", { name: "Save changes" }));
  expect(screen.getByText("Enter the role")).toBeInTheDocument();
  expect(screen.getByText(/Enter a full web address/)).toBeInTheDocument();
  expect(sent("PATCH", "/applications/a1")).toHaveLength(0);

  answer("PATCH /applications/a1", () => {
    throw new ApiError(422, "Too long", { role: "This role is too long" });
  });
  await user.clear(screen.getByLabelText("Link"));
  await user.type(screen.getByLabelText("Role"), "Intern");
  await user.click(screen.getByRole("button", { name: "Save changes" }));
  expect(await screen.findByText("This role is too long")).toBeInTheDocument();
  expect(screen.getByLabelText("Role")).toHaveValue("Intern");
});

test("deleting asks first, then goes back to the list", async () => {
  keep(makeApplication());
  const user = open("/applications/a1");
  await user.click(await screen.findByRole("button", { name: "Delete application" }));
  const dialog = await screen.findByRole("dialog", { name: "Delete this application?" });
  expect(sent("DELETE", "/applications/a1")).toHaveLength(0);
  await user.click(within(dialog).getByRole("button", { name: "Delete" }));
  expect(await screen.findByText("No applications yet")).toBeInTheDocument();
  expect(whereabouts()).toBe("/applications");
  expect(sent("GET", "/applications/a1")).toHaveLength(1);
});

test("an application is added by hand, with statuses that fit its kind", async () => {
  const added = makeApplication({ id: "a9", kind: "event", role: "Code Sprint" });
  keep(added);
  answer("POST /applications", () => withHistory(added));
  const user = open("/applications");
  await user.click(await screen.findByRole("button", { name: "Add application" }));
  const dialog = await screen.findByRole("dialog");
  await user.selectOptions(within(dialog).getByLabelText("Status"), "applied");
  expect(within(dialog).getByLabelText("Date you applied")).toHaveValue(today());
  await user.selectOptions(within(dialog).getByLabelText("Kind"), "event");
  expect(within(dialog).getByLabelText("Status")).toHaveValue("saved");
  await user.type(within(dialog).getByLabelText("Event"), "Code Sprint");
  await user.click(within(dialog).getByRole("button", { name: "Add application" }));
  expect(within(dialog).getByText("Enter the organiser")).toBeInTheDocument();
  await user.type(within(dialog).getByLabelText("Organiser"), "Malabar Club");
  await user.clear(within(dialog).getByLabelText("Date you registered"));
  await user.click(within(dialog).getByRole("button", { name: "Add application" }));
  await waitFor(() => expect(whereabouts()).toBe("/applications/a9"));
  expect(sent("POST", "/applications")[0]?.body).toEqual({
    kind: "event",
    organisation: "Malabar Club",
    role: "Code Sprint",
    link: null,
    status: "saved",
    applied_on: null,
    resume_id: null,
    deadline: null,
    notes: "",
  });
});

test("a CSV import reports what was added, skipped and wrong", async () => {
  keep();
  fake.upload.mockResolvedValue({
    added: 1,
    already_there: 2,
    problems: [{ row: 5, message: "“Aplied” is not a known status." }],
  });
  const user = open("/applications");
  await user.click(await screen.findByRole("button", { name: "Import CSV" }));
  await user.click(screen.getByRole("button", { name: "Download the template" }));
  expect(fake.saveFile).toHaveBeenCalledWith(
    "/applications/import-template",
    "applications-template.csv",
  );
  await user.click(screen.getByRole("button", { name: "Import" }));
  expect(screen.getByText("Choose a file first")).toBeInTheDocument();

  const file = new File(["organisation,role"], "mine.csv", { type: "text/csv" });
  await user.upload(screen.getByLabelText("Your CSV file"), file);
  await user.click(screen.getByRole("button", { name: "Import" }));
  expect(await screen.findByText("1 application added")).toBeInTheDocument();
  expect(fake.upload).toHaveBeenCalledWith("/applications/import", file);
  expect(screen.getByText("2 rows were already in your applications")).toBeInTheDocument();
  expect(
    screen.getByRole("row", { name: "5 “Aplied” is not a known status." }),
  ).toBeInTheDocument();
  expect(sent("GET", "/applications").length).toBeGreaterThan(1);
});

test("a file the server refuses can be replaced", async () => {
  keep();
  fake.upload.mockRejectedValue(new ApiError(422, "This file is not a CSV file."));
  const user = open("/applications");
  await user.click(await screen.findByRole("button", { name: "Import CSV" }));
  await user.upload(screen.getByLabelText("Your CSV file"), new File(["x"], "x.csv"));
  await user.click(screen.getByRole("button", { name: "Import" }));
  expect(await screen.findByText("This file is not a CSV file.")).toBeInTheDocument();
  expect(screen.getByLabelText("Your CSV file")).toBeEnabled();
});

test("an email draft opens with the address, and never claims to be sent", async () => {
  keep(makeApplication({ resume_id: "r1", resume_label: "Backend resume" }));
  const user = open("/applications/a1");
  await user.click(await screen.findByRole("button", { name: "Prepare an email" }));
  const dialog = await screen.findByRole("dialog");
  expect(within(dialog).getByText(/“Backend resume” attached/)).toBeInTheDocument();
  await user.type(within(dialog).getByLabelText("Send to"), "careers");
  await user.click(within(dialog).getByRole("button", { name: "Open draft" }));
  expect(within(dialog).getByText("Enter a full email address")).toBeInTheDocument();
  await user.type(within(dialog).getByLabelText("Send to"), "@banyan.example");
  await user.click(within(dialog).getByRole("button", { name: "Open draft" }));
  expect(await within(dialog).findByText(/Nothing has been sent yet/)).toBeInTheDocument();
  expect(fake.openFile).toHaveBeenCalledWith(
    "/applications/a1/email-draft",
    "application-email.eml",
    { to: "careers@banyan.example" },
  );
});

const offline = () => {
  throw new OfflineError();
};

test("offline, the list and the record can be read but not changed", async () => {
  answer("GET /applications", offline);
  answer("GET /applications/a1", offline);
  saved.copy = {
    syncedAt: "2027-01-05T10:40:00Z",
    openings: [],
    applications: [makeApplication({ notes: "Round two" })],
  };
  const user = open("/applications");
  await screen.findByText(/This is the copy from 5 Jan 2027/);
  expect(await screen.findByText("Platform Intern")).toBeInTheDocument();
  expect(screen.queryByRole("combobox")).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /Add|Import/ })).not.toBeInTheDocument();

  await user.click(screen.getByRole("link", { name: "Platform Intern" }));
  expect(await screen.findByText("Round two")).toBeInTheDocument();
  expect(screen.getByText("Connect to see the history.")).toBeInTheDocument();
  expect(screen.getByText(/Changing an application needs a connection/)).toBeInTheDocument();
  for (const role of ["textbox", "combobox"])
    expect(screen.queryByRole(role)).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /Delete|Save/ })).not.toBeInTheDocument();
});

test("text typed before the connection dropped is kept until it can be sent", async () => {
  keep(makeApplication());
  const user = open("/applications/a1");
  await user.type(await screen.findByLabelText("Notes"), "Long thoughts");
  answer("PATCH /applications/a1", offline);
  await user.click(screen.getByRole("button", { name: "Save changes" }));
  expect(await screen.findByText(/What you entered is still here/)).toBeInTheDocument();
  expect(screen.getByLabelText("Notes")).toHaveValue("Long thoughts");
  expect(screen.getByLabelText("Notes")).toBeDisabled();
  expect(screen.getByRole("button", { name: "Delete application" })).toBeDisabled();

  keep(makeApplication());
  fake.sync.mockResolvedValue({ syncedAt: "", openings: [], applications: [] });
  await user.click(screen.getAllByRole("button", { name: "Try again" }).at(-1) as HTMLElement);
  await waitFor(() => expect(screen.getByLabelText("Notes")).toBeEnabled());
  await user.click(screen.getByRole("button", { name: "Save changes" }));
  expect(await screen.findByText("Changes saved")).toBeInTheDocument();
});
