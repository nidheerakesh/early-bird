import type { Application } from "@/lib/types";
import { dueAlerts, showDueAlerts, SHOWN_SETTING, toNotifications } from "./alerts";
import { application, fake, resetFake, settings } from "./fake-bridge";

vi.mock("@/lib/bridge", async (original) => ({
  ...(await original<typeof import("@/lib/bridge")>()),
  bridge: (await import("./fake-bridge")).fake,
}));

beforeEach(resetFake);

/** Goes through days in order, remembering what was shown, and returns the days left on each. */
function run(applications: Application[], days: string[]): number[][] {
  let shown: string[] = [];
  return days.map((day) => {
    const result = dueAlerts(applications, shown, day);
    shown = result.shown;
    return result.due.map((item) => item.days);
  });
}

const everyDay = (from: number, to: number) =>
  Array.from({ length: to - from + 1 }, (_, n) => `2027-01-${String(from + n).padStart(2, "0")}`);

test("alerts come once at 3 days and once at 1 day", () => {
  const shown = run([application()], [...everyDay(5, 9), "2027-01-09", ...everyDay(10, 12)]);
  expect(shown).toEqual([[], [], [3], [], [1], [], [], [], []]);
});

test("after days away only the most urgent step is shown", () => {
  expect(run([application()], ["2027-01-04", "2027-01-08", "2027-01-08"])).toEqual([[], [2], []]);
  expect(run([application()], ["2027-01-04", "2027-01-09", "2027-01-10"])).toEqual([[], [1], []]);
  expect(run([application()], ["2027-01-04", "2027-01-10"])).toEqual([[], [0]]);
});

test("nothing is shown after the deadline", () => {
  expect(run([application()], ["2027-01-11", "2027-02-01"])).toEqual([[], []]);
});

test("only saved applications with a deadline count", () => {
  const others = [
    application({ status: "applied" }),
    application({ status: "registered", kind: "event" }),
    application({ deadline: null }),
  ];
  expect(run(others, everyDay(7, 10)).flat()).toEqual([]);
});

test("a moved deadline is announced again", () => {
  const first = dueAlerts([application()], [], "2027-01-07");
  const moved = application({ deadline: "2027-01-20" });
  expect(dueAlerts([moved], first.shown, "2027-01-08").due).toHaveLength(0);
  expect(dueAlerts([moved], first.shown, "2027-01-17").due).toHaveLength(1);
});

test("saving again after a change of status does not repeat an alert", () => {
  const first = dueAlerts([application()], [], "2027-01-07");
  const between = dueAlerts([application({ status: "applied" })], first.shown, "2027-01-07");
  expect(dueAlerts([application()], between.shown, "2027-01-08").due).toHaveLength(0);
});

test("what was shown is forgotten once the deadline has passed", () => {
  const first = dueAlerts([application()], [], "2027-01-09");
  expect(first.shown).toHaveLength(1);
  expect(dueAlerts([application()], first.shown, "2027-01-11").shown).toEqual([]);
});

test("a few alerts come one by one, many come as one", () => {
  const one = dueAlerts([application()], [], "2027-01-09").due;
  expect(toNotifications(one)).toEqual([
    {
      title: "Closes tomorrow: Data intern",
      body: "Example Labs, 10 Jan 2027. You saved this and haven't applied yet.",
    },
  ]);

  const many = ["A", "B", "C", "D", "E"].map((name, n) =>
    application({ id: name, organisation: name, deadline: `2027-01-${n < 4 ? 12 : 10}` }),
  );
  expect(toNotifications(dueAlerts(many, [], "2027-01-09").due)).toEqual([
    {
      title: "5 saved openings close soon",
      body: "E (tomorrow), A (in 3 days), B (in 3 days) and 2 more.",
    },
  ]);
});

test("an event without an organiser reads well", () => {
  const { due } = dueAlerts([application({ organisation: "" })], [], "2027-01-09");
  expect(toNotifications(due)[0]?.body).toMatch(/^10 Jan 2027\. /);
});

test("what was shown is remembered, also after a restart", async () => {
  await showDueAlerts([application()], "2027-01-09");
  await showDueAlerts([application()], "2027-01-09");
  expect(fake.notify).toHaveBeenCalledTimes(1);
  expect(settings.get(SHOWN_SETTING)).toContain("a1 2027-01-10 1");
});

test("an alert that could not be shown is tried again", async () => {
  fake.notify.mockRejectedValueOnce(new Error("no"));
  await expect(showDueAlerts([application()], "2027-01-09")).rejects.toThrow();
  await showDueAlerts([application()], "2027-01-09");
  expect(fake.notify).toHaveBeenCalledTimes(2);
});

test("a damaged memory is treated as empty", async () => {
  settings.set(SHOWN_SETTING, "{oops");
  await showDueAlerts([application()], "2027-01-09");
  expect(fake.notify).toHaveBeenCalledTimes(1);
});
