import { describeEvent, newestFirst, type StatusEvent } from "./history";

const event = (part: Partial<StatusEvent>): StatusEvent => ({
  id: "e1",
  old_status: "applied",
  new_status: "interview",
  origin: "manual",
  note: "",
  at: "2027-01-05T10:40:00Z",
  ...part,
});

test("changes are told in plain words, with the time in India", () => {
  expect(describeEvent(event({}))).toBe("Moved from Applied to Interview, 5 Jan 2027, 4:10 pm");
  expect(describeEvent(event({ old_status: null, new_status: "saved" }))).toBe(
    "Added as Saved, 5 Jan 2027, 4:10 pm",
  );
});

test("changes nobody made by hand say where they came from", () => {
  const said = (part: Partial<StatusEvent>) => describeEvent(event(part)).split(", 5 Jan")[0];
  expect(said({ new_status: "no_response", origin: "auto" })).toBe(
    "Moved from Applied to No response after 30 days of silence",
  );
  expect(said({ old_status: null, new_status: "applied", origin: "csv" })).toBe(
    "Added as Applied from a CSV file",
  );
  expect(said({ old_status: "saved", new_status: "applied", origin: "extension" })).toBe(
    "Moved from Saved to Applied by the browser extension",
  );
  expect(said({ old_status: "applied", new_status: "applied", origin: "extension" })).toBe(
    "Recorded again as Applied by the browser extension",
  );
});

test("the latest change comes first", () => {
  const list = [event({ id: "old", at: "2027-01-01T00:00:00Z" }), event({ id: "new" })];
  expect(newestFirst(list).map(({ id }) => id)).toEqual(["new", "old"]);
});
