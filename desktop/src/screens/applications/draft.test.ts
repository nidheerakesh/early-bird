import { expect, test } from "vitest";
import { check, emptyDraft } from "./draft";

test("only an event stored without an organiser may stay without one", () => {
  const draft = { ...emptyDraft, kind: "event" as const, role: "Sample Hack" };
  expect(check(draft).organisation).toBe("Enter the organiser");
  expect(check(draft, draft)).toEqual({});
  expect(check(draft, { ...draft, organisation: "Example Club" }).organisation).toBeDefined();
});
