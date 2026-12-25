import { screen, waitFor, within } from "@testing-library/react";
import { ApiError, OfflineError } from "@/lib/bridge";
import { today } from "@/lib/format";
import type { Opening, OpeningPage } from "@/lib/types";
import { answer, calls, fake, resetBridge, saved, sent } from "../applications/testing/fake-bridge";
import {
  makeApplication,
  makeOpening,
  open,
  resumes,
  whereabouts,
  withHistory,
} from "../applications/testing/render";

vi.mock("@/lib/bridge", async (original) => ({
  ...(await original<typeof import("@/lib/bridge")>()),
  bridge: (await import("../applications/testing/fake-bridge")).fake,
}));

const page = (items: Opening[], part: Partial<OpeningPage> = {}): OpeningPage => ({
  items,
  total: items.length,
  hidden_ineligible: 0,
  ...part,
});

const showList = (...items: Opening[]) => answer("GET /openings", () => page(items));
const offline = () => {
  throw new OfflineError();
};
const lastQuery = () => sent("GET", "/openings").at(-1)?.query;

beforeEach(resetBridge);

test("filters go to the server and stay in the address", async () => {
  showList(makeOpening());
  const user = open("/openings");
  await screen.findByText("Backend Intern");
  expect(lastQuery()).toMatchObject({ sort: "deadline", limit: 50, show_all: undefined });

  await user.type(screen.getByLabelText("Search"), "back");
  await waitFor(() => expect(lastQuery()).toMatchObject({ q: "back" }));
  expect(sent("GET", "/openings")).toHaveLength(2); // Not one request per letter.

  await user.click(screen.getByRole("button", { name: "Type" }));
  await user.click(screen.getByLabelText("Internship"));
  await user.click(screen.getByLabelText("Research program"));
  await user.keyboard("{Escape}");
  expect(screen.queryByLabelText("Hackathon")).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Type: 2 chosen" })).toHaveFocus();
  await waitFor(() =>
    expect(lastQuery()).toMatchObject({ q: "back", type: ["internship", "research"] }),
  );
  expect(whereabouts()).toBe("/openings?q=back&type=internship&type=research");

  await user.click(screen.getByRole("button", { name: "Clear filters" }));
  await waitFor(() => expect(whereabouts()).toBe("/openings"));
  expect(screen.getByLabelText("Search")).toHaveValue("");
});

test("says how many are hidden, and shows them on request", async () => {
  answer("GET /openings", ({ query }) =>
    query?.show_all
      ? page([
          makeOpening(),
          makeOpening({
            id: "o2",
            role: "Winter Fellow",
            eligibility: "ineligible",
            eligibility_reason: "For semester 5 or 6.",
          }),
        ])
      : page([makeOpening()], { hidden_ineligible: 1 }),
  );
  const user = open("/openings");
  await user.click(await screen.findByLabelText("Show all (1 hidden because you can't apply)"));
  const row = (await screen.findByText("Winter Fellow")).closest("li") as HTMLElement;
  expect(within(row).getByText("You can't apply")).toBeInTheDocument();
  expect(within(row).getByText(/For semester 5 or 6/)).toBeInTheDocument();
  expect(whereabouts()).toBe("/openings?all=1");
});

test("rows carry the labels that matter, and none for the usual case", async () => {
  showList(
    makeOpening({ is_unpaid: true, is_private: true }),
    makeOpening({
      id: "o2",
      role: "Summer Program",
      status: "upcoming",
      eligibility: "unclear",
      dates_expected: true,
      deadline: "2026-03-31",
      dates_source_url: "https://summer.example/2026",
    }),
  );
  const user = open("/openings");
  const first = (await screen.findByText("Backend Intern")).closest("li") as HTMLElement;
  expect(within(first).getByText("Unpaid")).toBeInTheDocument();
  expect(within(first).getByText("From your alerts")).toBeInTheDocument();
  expect(within(first).queryByText("Eligibility unclear")).not.toBeInTheDocument();

  const second = screen.getByText("Summer Program").closest("li") as HTMLElement;
  expect(within(second).getByText("Expected")).toBeInTheDocument();
  expect(within(second).getByText("Eligibility unclear")).toBeInTheDocument();
  await user.click(within(second).getByRole("link", { name: "See last year’s dates" }));
  expect(fake.openLink).toHaveBeenCalledWith("https://summer.example/2026");
});

test("shows more when there is more", async () => {
  answer("GET /openings", () => page([makeOpening()], { total: 120 }));
  const user = open("/openings");
  await user.click(await screen.findByRole("button", { name: "Show more" }));
  await waitFor(() => expect(lastQuery()).toMatchObject({ limit: 100 }));
});

test("an empty list says whether to wait, clear filters or show all", async () => {
  showList();
  const user = open("/openings?q=zebra");
  expect(await screen.findByText("No openings match these filters")).toBeInTheDocument();
  await user.click(screen.getAllByRole("button", { name: "Clear filters" })[1] as HTMLElement);
  expect(await screen.findByText("No openings yet")).toBeInTheDocument();
});

test("a failed load says why and can be tried again", async () => {
  answer("GET /openings", () => {
    throw new ApiError(500, "The database is restarting.");
  });
  const user = open("/openings");
  expect(await screen.findByText("The openings could not be loaded")).toBeInTheDocument();
  expect(screen.getByText("The database is restarting.")).toBeInTheDocument();
  showList(makeOpening());
  await user.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByText("Backend Intern")).toBeInTheDocument();
});

/** A server that remembers what was tracked. */
function trackable(first: Opening) {
  let opening = first;
  answer("GET /openings", () => page([opening]));
  answer(`GET /openings/${first.id}`, () => opening);
  answer("GET /resumes", () => resumes);
  answer("POST /applications/from-opening", ({ body }) => {
    const { status } = body as { status: Opening["application_status"] };
    opening = { ...opening, application_id: "a1", application_status: status };
    return withHistory(makeApplication());
  });
}

test("an opening is saved, then marked as applied with a date and resume", async () => {
  trackable(makeOpening());
  const user = open("/openings/o1");
  const dialog = await screen.findByRole("dialog", { name: "Backend Intern" });
  await user.click(within(dialog).getByRole("button", { name: "Save" }));
  expect(await within(dialog).findByText(/In your applications as Saved/)).toBeInTheDocument();
  expect(within(dialog).getByRole("link", { name: "See application" })).toHaveAttribute(
    "href",
    "/applications/a1",
  );

  await user.click(within(dialog).getByRole("button", { name: "Mark as applied" }));
  expect(await within(dialog).findByLabelText("Date you applied")).toHaveValue(today());
  await waitFor(() => expect(within(dialog).getByLabelText("Resume used")).toHaveValue("r1"));
  await user.selectOptions(within(dialog).getByLabelText("Resume used"), "r2");
  await user.click(within(dialog).getByRole("button", { name: "Mark as applied" }));
  expect(await within(dialog).findByText(/In your applications as Applied/)).toBeInTheDocument();
  expect(within(dialog).queryByRole("button", { name: /Mark as/ })).not.toBeInTheDocument();

  expect(sent("POST", "/applications/from-opening").map(({ body }) => body)).toEqual([
    { opening_id: "o1", status: "saved" },
    { opening_id: "o1", status: "applied", applied_on: today(), resume_id: "r2" },
  ]);
});

test("a hackathon is marked as registered, with no resume unless one is chosen", async () => {
  trackable(makeOpening({ type: "hackathon", role: "Backwater Hacks" }));
  const user = open("/openings/o1");
  await user.click(await screen.findByRole("button", { name: "Mark as registered" }));
  await waitFor(() =>
    expect(screen.getByRole("option", { name: "Research resume" })).toBeVisible(),
  );
  await user.click(screen.getByRole("button", { name: "Mark as registered" }));
  await screen.findByText(/In your applications as Registered/);
  expect(sent("POST", "/applications/from-opening")[0]?.body).toEqual({
    opening_id: "o1",
    status: "registered",
    applied_on: today(),
    resume_id: null,
  });
});

test("saving works from the row", async () => {
  trackable(makeOpening());
  const user = open("/openings");
  await user.click(
    await screen.findByRole("button", { name: "Save Backend Intern, Samudra Systems" }),
  );
  expect(await screen.findByText("Saved to your applications")).toBeInTheDocument();
  expect(await screen.findByRole("link", { name: /^Saved/ })).toHaveAttribute(
    "href",
    "/applications/a1",
  );
});

test("a save the server refuses is said, and can be tried again", async () => {
  trackable(makeOpening());
  answer("POST /applications/from-opening", () => {
    throw new ApiError(429, "Too many requests. Wait a minute.");
  });
  const user = open("/openings");
  const save = await screen.findByRole("button", { name: /^Save/ });
  await user.click(save);
  expect(await screen.findByText("Too many requests. Wait a minute.")).toBeInTheDocument();
  expect(save).toBeEnabled();
});

test("a future date and a server refusal stay on the form", async () => {
  trackable(makeOpening());
  answer("POST /applications/from-opening", () => {
    throw new ApiError(404, "This opening was removed.");
  });
  const user = open("/openings/o1");
  await user.click(await screen.findByRole("button", { name: "Mark as applied" }));
  const day = screen.getByLabelText("Date you applied");
  await user.clear(day);
  await user.type(day, "2999-01-01");
  await waitFor(() => expect(screen.getByLabelText("Resume used")).toHaveValue("r1"));
  await user.click(screen.getByRole("button", { name: "Mark as applied" }));
  expect(screen.getByText("This date is in the future")).toBeInTheDocument();
  await user.clear(day);
  await user.type(day, "2026-01-02");
  await user.click(screen.getByRole("button", { name: "Mark as applied" }));
  expect(await screen.findByText("This opening was removed.")).toBeInTheDocument();
});

test("the details show every fact and source, as text, and open links outside the app", async () => {
  const opening = makeOpening({
    eligibility_text: "<b>Batch of 2027</b>",
    sources: [
      {
        source_id: "s2",
        source_name: "Job Board",
        url: "https://board.example/1",
        is_official: false,
        attribution_label: "Jobs by Job Board",
        attribution_url: "https://board.example/",
      },
      {
        source_id: "s3",
        source_name: "Odd source",
        url: "javascript:alert(1)",
        is_official: false,
        attribution_label: null,
        attribution_url: null,
      },
    ],
  });
  showList(opening);
  answer("GET /openings/o1", () => opening);
  const user = open("/openings/o1?type=internship");
  const dialog = await screen.findByRole("dialog", { name: "Backend Intern" });
  expect(within(dialog).getByText("<b>Batch of 2027</b>")).toBeInTheDocument();
  expect(within(dialog).getByText(/Last checked 4 Jan 2027, 7:05 am/)).toBeInTheDocument();
  expect(within(dialog).queryByRole("link", { name: "Odd source" })).not.toBeInTheDocument();
  expect(within(dialog).queryByRole("link", { name: /Correct/ })).not.toBeInTheDocument();

  await user.click(within(dialog).getByRole("link", { name: "Jobs by Job Board" }));
  await user.click(within(dialog).getByRole("link", { name: "Open official page" }));
  expect(fake.openLink.mock.calls).toEqual([
    ["https://board.example/"],
    ["https://samudra.example/jobs/1"],
  ]);

  await user.click(within(dialog).getByRole("button", { name: "Close" }));
  await waitFor(() => expect(whereabouts()).toBe("/openings?type=internship"));
  expect(screen.getByRole("link", { name: "Backend Intern" })).toHaveFocus();
});

test("only admins get the link to correct an opening", async () => {
  saved.user = { role: "admin" };
  trackable(makeOpening());
  open("/openings/o1");
  expect(await screen.findByRole("link", { name: "Correct this opening" })).toHaveAttribute(
    "href",
    "/admin/openings/o1",
  );
});

test("an opening that is gone says so", async () => {
  showList();
  answer("GET /openings/o9", () => {
    throw new ApiError(404, "This opening is no longer listed.");
  });
  open("/openings/o9");
  expect(await screen.findByText("This opening is no longer listed.")).toBeInTheDocument();
});

test("a source suggestion is checked, sent and confirmed", async () => {
  showList();
  answer("POST /source-suggestions", () => ({}));
  const user = open("/openings");
  await user.click(await screen.findByRole("button", { name: "Suggest a source" }));
  await user.type(screen.getByLabelText("Name"), "Campus Board");
  await user.type(screen.getByLabelText("Web address"), "board.example");
  await user.click(screen.getByRole("button", { name: "Send suggestion" }));
  expect(screen.getByText(/Enter a full web address/)).toBeInTheDocument();
  expect(sent("POST", "/source-suggestions")).toHaveLength(0);

  await user.clear(screen.getByLabelText("Web address"));
  await user.type(screen.getByLabelText("Web address"), "https://board.example");
  await user.click(screen.getByRole("button", { name: "Send suggestion" }));
  expect(await screen.findByText("Suggestion sent to the admins")).toBeInTheDocument();
  expect(sent("POST", "/source-suggestions")[0]?.body).toEqual({
    name: "Campus Board",
    url: "https://board.example",
    note: "",
  });
});

test("offline, the saved copy is filtered here and nothing can be changed", async () => {
  answer("GET /openings", offline);
  answer("GET /openings/o1", offline);
  saved.copy = {
    syncedAt: "2027-01-05T10:40:00Z",
    openings: [
      makeOpening(),
      makeOpening({ id: "o2", role: "Data Intern" }),
      makeOpening({ id: "o3", role: "Winter Fellow", eligibility: "ineligible" }),
    ],
    applications: [],
  };
  const user = open("/openings?q=intern");
  expect(await screen.findByText(/This is the copy from 5 Jan 2027, 4:10 pm/)).toBeInTheDocument();
  expect(await screen.findByText("2 openings")).toBeInTheDocument();
  const before = calls.length;
  await user.clear(screen.getByLabelText("Search"));
  await user.type(screen.getByLabelText("Search"), "data");
  expect(await screen.findByText("1 opening")).toBeInTheDocument();
  expect(calls).toHaveLength(before);

  expect(screen.queryByRole("button", { name: /^Save/ })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Suggest a source" })).not.toBeInTheDocument();
  await user.click(screen.getByRole("link", { name: "Data Intern" }));
  const dialog = await screen.findByRole("dialog");
  expect(within(dialog).getByText("Saving this needs a connection.")).toBeInTheDocument();
  expect(within(dialog).queryByRole("button", { name: /Save|Mark/ })).not.toBeInTheDocument();
});

test("offline with no copy, and back online again", async () => {
  answer("GET /openings", offline);
  const user = open("/openings");
  expect(await screen.findByText(/no copy is kept on this computer yet/)).toBeInTheDocument();
  showList(makeOpening());
  fake.sync.mockResolvedValue({ syncedAt: "", openings: [], applications: [] });
  await user.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByText("Backend Intern")).toBeInTheDocument();
});
