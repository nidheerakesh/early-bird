import { makeOpening } from "../applications/testing/render";
import { clearFilters, filterCopy, readFilters, toQuery, writeFilters } from "./filters";

const read = (text: string) => readFilters(new URLSearchParams(text));
const now = "2027-01-05";

test("filters become the server's query", () => {
  const filters = read(
    "q=intern&location=kochi&type=internship&type=research&field=ml&mode=remote" +
      "&status=upcoming&within=7&sort=newest&all=1",
  );
  expect(toQuery(filters, 50, now)).toEqual({
    q: "intern",
    location: "kochi",
    type: ["internship", "research"],
    role_category: ["ml"],
    work_mode: ["remote"],
    status: ["upcoming"],
    deadline_before: "2027-01-12",
    show_all: true,
    sort: "newest",
    limit: 50,
  });
});

test("unknown values in the address are ignored", () => {
  expect(read("type=party&within=9000&sort=price&status=open")).toEqual(read("status=open"));
});

test("the address keeps every filter, and clearing keeps the order and Show all", () => {
  const text =
    "q=a&location=b&type=job&field=data&mode=onsite&status=open&within=30&sort=newest&all=1";
  expect(writeFilters(read(text)).toString()).toBe(text);
  expect(writeFilters(clearFilters(read(text))).toString()).toBe("sort=newest&all=1");
});

test("the offline copy is filtered the same way", () => {
  const openings = [
    makeOpening({ id: "late", deadline: "2027-02-20" }),
    makeOpening({ id: "soon", deadline: "2027-01-07", location: "Kochi, Kerala" }),
    makeOpening({ id: "undated", first_seen_at: "2027-01-04T00:00:00Z", type: "job" }),
    makeOpening({ id: "expected", dates_expected: true, deadline: "2026-03-01" }),
    makeOpening({ id: "not-for-me", eligibility: "ineligible" }),
    makeOpening({ id: "unclear", eligibility: "unclear", role: "Data Fellow" }),
    makeOpening({ id: "closed", status: "closed" }),
    makeOpening({ id: "passed", deadline: "2027-01-04" }), // Open when it was copied.
  ];
  const ids = (text: string) => filterCopy(openings, read(text), now).items.map(({ id }) => id);

  expect(ids("")).toEqual(["soon", "late", "undated", "expected", "unclear"]);
  expect(filterCopy(openings, read(""), now)).toMatchObject({ total: 5, hidden_ineligible: 1 });
  expect(ids("all=1")).toContain("not-for-me");
  expect(ids("sort=newest")[0]).toBe("undated");
  expect(ids("within=7")).toEqual(["soon"]);
  expect(ids("location=kochi")).toEqual(["soon"]);
  expect(ids("q=samudra+FELLOW")).toEqual(["unclear"]);
  expect(ids("type=job")).toEqual(["undated"]);
  expect(ids("status=closed")).toEqual(["passed", "closed"]);
  expect(
    filterCopy([makeOpening({ location: "", work_mode: "remote" })], read("location=remote"), now)
      .total,
  ).toBe(1);
});
