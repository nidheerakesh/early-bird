import { makeOpening } from "../applications/testing/render";
import { deadlineWords, eventDays, rowFacts, teamText } from "./words";

const now = "2027-01-05";
const words = (part: Parameters<typeof makeOpening>[0]) => deadlineWords(makeOpening(part), now);

test("a close deadline is called out in words, not only in colour", () => {
  expect(words({ deadline: "2027-01-08" })).toEqual({
    main: "3 days left",
    sub: "Closing soon, 8 Jan 2027",
    tone: "soon",
  });
  expect(words({ deadline: "2027-01-05" })).toMatchObject({ main: "Closes today", tone: "today" });
  expect(words({ deadline: "2027-01-13" })).toEqual({
    main: "8 days left",
    sub: "13 Jan 2027",
    tone: "plain",
  });
});

test("last year's dates are never counted down", () => {
  expect(words({ status: "upcoming", dates_expected: true, deadline: "2026-03-31" })).toMatchObject(
    { main: "Expected", sub: "Last round closed 31 Mar 2026" },
  );
  expect(words({ status: "upcoming", dates_expected: true })).toMatchObject({
    main: "Expected",
    sub: "Dates not announced yet",
  });
});

test("missing, upcoming and closed dates are said plainly", () => {
  expect(words({})).toMatchObject({ main: "No deadline given" });
  expect(words({ status: "upcoming", opening_date: "2027-02-01" })).toMatchObject({
    main: "Opens 1 Feb 2027",
    sub: "No deadline given",
  });
  expect(words({ status: "closed", deadline: "2027-01-03" }).main).toBe("Closed 2 days ago");
  expect(words({ status: "closed", deadline: "2027-02-03" }).main).toBe("Closed");
});

test("hackathons show format, dates, team size and prize", () => {
  const event = makeOpening({
    type: "hackathon",
    location: "Kochi",
    work_mode: "remote",
    team_size_min: 2,
    team_size_max: 4,
    prize: "₹50,000",
    event_start: "2027-02-06",
    event_end: "2027-02-07",
  });
  expect(rowFacts(event)).toEqual([
    "Online",
    "Kochi",
    "6 Feb 2027 to 7 Feb 2027",
    "Teams of 2 to 4",
    "Prize ₹50,000",
  ]);
});

test("team sizes and single days", () => {
  const team = (min: number | null, max: number | null) =>
    teamText(makeOpening({ team_size_min: min, team_size_max: max }));
  expect(team(1, 1)).toBe("Individual");
  expect(team(3, 3)).toBe("Teams of 3");
  expect(team(null, 4)).toBe("Teams of up to 4");
  expect(team(2, null)).toBe("Teams of 2 or more");
  expect(team(null, null)).toBe("");
  expect(eventDays(makeOpening({ event_start: "2027-02-06", event_end: "2027-02-06" }))).toBe(
    "6 Feb 2027",
  );
});

test("the same fact is not said twice", () => {
  expect(rowFacts(makeOpening({ location: "Remote", work_mode: "remote" }))).toEqual(["Remote"]);
});
