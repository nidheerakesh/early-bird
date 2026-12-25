import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ApiError } from "@/lib/bridge";
import type { Me, Opening, ScanRun, Source } from "@/lib/types";
import { answers, fakeBridge, resetServer, sent, student } from "@/screens/settings/fake-server";
import { show } from "@/screens/settings/testing";
import { toCorrection, toCorrectionForm } from "./correction";
import { toConfig } from "./source-config";

vi.mock("@/lib/bridge", async (original) => ({
  ...(await original<typeof import("@/lib/bridge")>()),
  bridge: (await import("@/screens/settings/fake-server")).fakeBridge,
}));

const admin: Me = { ...student, role: "admin" };

beforeEach(() => {
  resetServer();
  answers.set("GET /me", () => admin);
});

test("students get a short message and nothing is loaded", async () => {
  answers.set("GET /me", () => student);
  show("/admin/users");
  expect(await screen.findByText(/Only admins can use this page/)).toBeVisible();
  expect(sent("GET", "/admin/users")).toHaveLength(0);
});

const source = (change: Partial<Source>): Source => ({
  id: "s1",
  name: "Example Robotics",
  kind: "greenhouse",
  url: "https://jobs.example/robotics",
  config: { board: "robotics" },
  enabled: true,
  paused_reason: null,
  min_seconds_between_requests: 1,
  attribution_label: null,
  attribution_url: null,
  robots_checked_at: null,
  robots_allowed: null,
  terms_checked_on: "2026-12-20",
  terms_note: "",
  last_success_at: "2026-12-25T01:30:00Z",
  last_error: null,
  last_error_at: null,
  ...change,
});

describe("sources", () => {
  let all: Source[];
  beforeEach(() => {
    all = [source({})];
    answers.set("GET /admin/sources", () => all);
    answers.set("PATCH /admin/sources/s1", (body) => ({ ...all[0], ...(body as object) }));
    answers.set("POST /admin/sources", (body) =>
      source({ id: "new", enabled: false, ...(body as object) }),
    );
  });

  test("a paused source says why and can be turned on again", async () => {
    all = [source({ paused_reason: "robots.txt no longer allows this page" })];
    show("/admin/sources");
    expect(await screen.findByText("Paused")).toBeVisible();
    expect(screen.getByText("Paused: robots.txt no longer allows this page")).toBeVisible();
    await userEvent.click(screen.getByRole("button", { name: "Turn on Example Robotics" }));
    await screen.findByText("Example Robotics is on");
    expect(sent("PATCH", "/admin/sources/s1")).toEqual([{ enabled: true }]);
  });

  test("turning on a source whose terms were not checked asks first", async () => {
    all = [source({ enabled: false, terms_checked_on: null })];
    show("/admin/sources");
    await userEvent.click(await screen.findByRole("button", { name: "Turn on Example Robotics" }));
    expect(sent("PATCH", "/admin/sources/s1")).toEqual([]);
    await userEvent.click(screen.getByRole("button", { name: "Turn on anyway" }));
    await waitFor(() => expect(sent("PATCH", "/admin/sources/s1")).toEqual([{ enabled: true }]));
  });

  test("a company feed is added from its job page address", async () => {
    show("/admin/sources");
    await userEvent.click(await screen.findByRole("button", { name: "Add a source" }));
    const dialog = within(screen.getByRole("dialog"));
    await userEvent.click(dialog.getByRole("button", { name: "Add source" }));
    expect(dialog.getByText(/Enter a name/)).toBeVisible();
    await userEvent.selectOptions(dialog.getByLabelText("Kind"), "lever");
    await userEvent.type(dialog.getByLabelText("Name"), "Example Pay");
    await userEvent.type(
      dialog.getByLabelText("Company’s short name on Lever"),
      "https://jobs.lever.co/examplepay/123",
    );
    await userEvent.click(dialog.getByRole("button", { name: "Add source" }));
    await screen.findByText("Example Pay added. Turn it on when you are ready.");
    expect(sent("POST", "/admin/sources")).toEqual([
      {
        name: "Example Pay",
        kind: "lever",
        config: { company: "examplepay" },
        terms_checked_on: null,
        terms_note: "",
      },
    ]);
  });

  test("editing sends only what changed", async () => {
    show("/admin/sources");
    await userEvent.click(await screen.findByRole("button", { name: "Edit Example Robotics" }));
    const dialog = within(screen.getByRole("dialog"));
    await userEvent.type(dialog.getByLabelText("Terms note"), "Public feed");
    await userEvent.click(dialog.getByRole("button", { name: "Save" }));
    await screen.findByText("Example Robotics saved");
    expect(sent("PATCH", "/admin/sources/s1")).toEqual([{ terms_note: "Public feed" }]);
  });

  test("the server's reason for refusing is shown in the form", async () => {
    answers.set("POST /admin/sources", () => {
      throw new ApiError(409, "A source with this name already exists.");
    });
    show("/admin/sources");
    await userEvent.click(await screen.findByRole("button", { name: "Add a source" }));
    const dialog = within(screen.getByRole("dialog"));
    await userEvent.type(dialog.getByLabelText("Name"), "Example Robotics");
    await userEvent.type(dialog.getByLabelText("Company’s short name on Greenhouse"), "robotics");
    await userEvent.click(dialog.getByRole("button", { name: "Add source" }));
    expect(await dialog.findByRole("alert")).toHaveTextContent("already exists");
  });

  test("each kind turns its text into the config the readers expect", () => {
    expect(toConfig("greenhouse", "robotics", { extra: 1 })).toEqual({
      board: "robotics",
      extra: 1,
    });
    expect(toConfig("jsearch", "ml intern\n\nsde intern\nml intern")).toEqual({
      queries: ["ml intern", "sde intern"],
    });
    expect(toConfig("adzuna", "data intern")).toEqual({ queries: ["data intern"] });
    expect(toConfig("alert_email", "@Mail.Example, jobs@alerts.example")).toEqual({
      sender_domains: ["mail.example", "alerts.example"],
    });
    expect(() => toConfig("alert_email", "not a domain")).toThrow(/not a domain/);
    expect(() => toConfig("lever", "two words")).toThrow(/short name/);
    expect(() => toConfig("jsearch", " \n")).toThrow(/at least one/);
  });
});

test("suggestions are decided, and their links open outside the app", async () => {
  const item = {
    id: "g1",
    name: "Example Lab",
    url: "https://lab.example/jobs",
    note: "<b>Summer</b> openings",
    status: "pending",
    created_at: "2026-12-20T05:00:00Z",
  };
  answers.set("GET /admin/source-suggestions", () => [
    item,
    { ...item, id: "g2", name: "Odd link", url: "javascript:alert(1)" },
  ]);
  answers.set("PATCH /admin/source-suggestions/g1", () => ({ ...item, status: "accepted" }));
  show("/admin/suggestions");
  await userEvent.click(await screen.findByRole("button", { name: "https://lab.example/jobs" }));
  expect(fakeBridge.openLink).toHaveBeenCalledWith("https://lab.example/jobs");
  expect(screen.queryByRole("button", { name: "javascript:alert(1)" })).not.toBeInTheDocument();
  expect(screen.getAllByText("<b>Summer</b> openings")).toHaveLength(2);
  await userEvent.click(screen.getByRole("button", { name: "Accept Example Lab" }));
  await screen.findByText("Example Lab accepted. Add it under Sources.");
  expect(sent("PATCH", "/admin/source-suggestions/g1")).toEqual([{ status: "accepted" }]);
});

test("a scan's failures come first, and a new scan can be asked for", async () => {
  const result = { message: "", added: 0, updated: 0, closed: 0, unchanged: 4 };
  const run: ScanRun = {
    id: "r1",
    trigger: "scheduled",
    run_date: "2026-12-25",
    started_at: "2026-12-25T01:30:00Z",
    finished_at: "2026-12-25T01:33:00Z",
    results: [
      { ...result, source_name: "Alpha", outcome: "ok", added: 2 },
      { ...result, source_name: "Zeta", outcome: "failed", message: "Took too long" },
      { ...result, source_name: "Beta", outcome: "skipped" },
    ],
  };
  answers.set("GET /admin/scan-runs", () => [run]);
  answers.set("POST /admin/scan-runs", () => ({ message: "The scan starts within a minute." }));
  show("/admin/scans");
  const rows = (await screen.findAllByRole("row")).slice(1).map((row) => row.textContent);
  expect(rows[0]).toMatch(/^ZetaFailedTook too long/);
  expect(rows[1]).toMatch(/^BetaSkipped/);
  expect(rows[2]).toMatch(/^Alpha/);
  expect(screen.getByText("1 failed, 1 read, 1 skipped, 2 new openings")).toBeVisible();
  await userEvent.click(screen.getByRole("button", { name: "Scan now" }));
  expect(await screen.findByText("The scan starts within a minute.")).toBeVisible();
});

test("roles change only after confirming, and never for yourself", async () => {
  const user = { role: "student", created_at: "2026-12-03T05:00:00Z" };
  answers.set("GET /admin/users", () => [
    { id: admin.id, email: admin.email, role: "admin", created_at: admin.created_at },
    { ...user, id: "u2", email: "ravi@college.example" },
  ]);
  answers.set("PATCH /admin/users/u2", () => ({ ...user, id: "u2", role: "admin" }));
  show("/admin/users");
  expect(
    await screen.findByText(/cannot see anyone’s profile, resumes or applications/),
  ).toBeVisible();
  const make = await screen.findByRole("button", { name: "Make admin: ravi@college.example" });
  expect(screen.getByText("You")).toBeVisible();
  expect(screen.queryByRole("button", { name: /Remove admin/ })).not.toBeInTheDocument();
  await userEvent.click(make);
  expect(sent("PATCH", "/admin/users/u2")).toEqual([]);
  await userEvent.click(
    within(screen.getByRole("dialog")).getByRole("button", { name: "Make admin" }),
  );
  await screen.findByText("ravi@college.example is now an admin");
  expect(sent("PATCH", "/admin/users/u2")).toEqual([{ role: "admin" }]);
});

describe("corrections", () => {
  const opening: Opening = {
    id: "o1",
    type: "internship",
    status: "open",
    organisation: "Example Labs",
    role: "Research intern",
    role_category: "research",
    location: "Kochi",
    work_mode: "onsite",
    eligibility: "unclear",
    eligibility_reason: "",
    eligibility_text: "",
    eligible_batches: [2028],
    eligible_branches: [],
    eligible_semesters: [],
    min_cpi: null,
    opening_date: null,
    deadline: "2027-01-20",
    dates_expected: false,
    dates_source_url: "https://labs.example/dates",
    stipend: "",
    is_unpaid: false,
    official_url: "https://labs.example/intern",
    team_size_min: null,
    team_size_max: null,
    prize: "",
    event_start: null,
    event_end: null,
    first_seen_at: "2026-12-20T05:00:00Z",
    last_checked_at: "2026-12-25T01:30:00Z",
    is_private: false,
    application_id: null,
    application_status: null,
    sources: [],
  };

  test("only changed fields are sent, and an emptied date is sent as null", async () => {
    answers.set("GET /openings/o1", () => opening);
    answers.set("PATCH /admin/openings/o1", (body) => ({ ...opening, ...(body as object) }));
    show("/admin/openings/o1");
    const stipend = await screen.findByLabelText("Stipend or pay");
    expect(screen.getByText(/later scans do not overwrite them/)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Save correction" })).not.toBeInTheDocument();
    await userEvent.type(stipend, "₹20,000 a month");
    await userEvent.clear(screen.getByLabelText("Deadline"));
    await userEvent.clear(screen.getByLabelText("Batch years"));
    await userEvent.type(screen.getByLabelText("Batch years"), "2027, 2028");
    await userEvent.click(screen.getByRole("button", { name: "Save correction" }));
    await screen.findByText("Opening corrected");
    expect(sent("PATCH", "/admin/openings/o1")).toEqual([
      { stipend: "₹20,000 a month", deadline: null, eligible_batches: [2027, 2028] },
    ]);
  });

  test("leaving with changes asks first", async () => {
    answers.set("GET /openings/o1", () => opening);
    show("/admin/openings/o1");
    await userEvent.type(await screen.findByLabelText("Location"), "!");
    await userEvent.click(screen.getByRole("link", { name: "Users" }));
    expect(screen.getByRole("dialog", { name: "Leave without saving?" })).toBeVisible();
  });

  test("an opening that is gone says so", async () => {
    answers.set("GET /openings/o2", () => {
      throw new ApiError(404, "This opening is no longer listed.");
    });
    show("/admin/openings/o2");
    expect(await screen.findByText("This opening is no longer listed.")).toBeVisible();
  });

  test("mistakes are caught, and an untouched form sends nothing", () => {
    const form = toCorrectionForm(opening);
    expect(toCorrection(opening, form)).toEqual({ body: {}, errors: {} });
    const errors = (change: Partial<typeof form>) =>
      Object.keys(toCorrection(opening, { ...form, ...change }).errors);
    expect(errors({ dates_source_url: "" })).toEqual(["dates_source_url"]);
    expect(errors({ opening_date: "2027-02-01" })).toEqual(["deadline"]);
    expect(errors({ role: " " })).toEqual(["role"]);
    expect(errors({ official_url: "labs.example" })).toEqual(["official_url"]);
    expect(errors({ min_cpi: "12" })).toEqual(["min_cpi"]);
    expect(errors({ eligible_semesters: "5 or 6" })).toEqual(["eligible_semesters"]);
    expect(errors({ team_size_min: "4", team_size_max: "2" })).toEqual(["team_size_max"]);
  });
});
