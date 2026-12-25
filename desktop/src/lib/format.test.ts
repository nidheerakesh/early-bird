import { daysUntil, deadlineText, formatDay, today } from "./format";

test("today follows India, not the computer's time zone", () => {
  expect(today(new Date("2027-01-04T19:00:00Z"))).toBe("2027-01-05");
  expect(today(new Date("2027-01-04T18:00:00Z"))).toBe("2027-01-04");
});

test("deadlines are counted in whole days", () => {
  expect(daysUntil("2027-03-01", "2027-02-26")).toBe(3);
  expect(deadlineText("2027-02-26", "2027-02-26")).toBe("Closes today");
  expect(deadlineText("2027-02-27", "2027-02-26")).toBe("1 day left");
  expect(deadlineText("2027-02-24", "2027-02-26")).toBe("Closed 2 days ago");
});

test("days are written the Indian way", () => {
  expect(formatDay("2027-03-15")).toBe("15 Mar 2027");
});
