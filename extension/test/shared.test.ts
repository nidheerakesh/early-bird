import { describe, expect, it } from "vitest";
import { isAfterSending, recordAddress } from "../src/shared/canonical";
import { fromTitle } from "../src/shared/page-title";
import { suggestResume } from "../src/shared/resume-choice";
import { originPattern, parseServerAddress } from "../src/shared/server-address";
import { siteOf } from "../src/shared/sites";
import { findOption } from "../src/shared/text";
import { RESUMES } from "./people";

describe("server address", () => {
  it.each([
    ["https://openings.example", "https://openings.example"],
    [" openings.example/ ", "https://openings.example"],
    ["https://openings.example:8443/app?x=1", "https://openings.example:8443"],
  ])("accepts %s", (typed, origin) => {
    expect(parseServerAddress(typed, false)).toEqual({ ok: true, origin });
  });

  it.each([
    "",
    "http://openings.example",
    "http://localhost:8000",
    "ftp://openings.example",
    "javascript:alert(1)",
    `https://${"someone"}:x@openings.example`,
    "https://",
  ])("refuses %s", (typed) => {
    expect(parseServerAddress(typed, false).ok).toBe(false);
  });

  it("allows only this computer over http, and only in a development build", () => {
    expect(parseServerAddress("http://localhost:8000", true).ok).toBe(true);
    expect(parseServerAddress("http://localhost.evil.example", true).ok).toBe(false);
    expect(parseServerAddress("http://openings.example", true).ok).toBe(false);
  });

  it("asks for that one host", () => {
    expect(originPattern("https://openings.example:8443")).toBe("https://openings.example/*");
  });
});

describe("sites", () => {
  it.each([
    "https://linkedin.com/jobs/view/1",
    "https://www.linkedin.com/jobs?gh_jid=1",
    "https://in.linkedin.com/",
    "https://WWW.LINKEDIN.COM./jobs",
    "http://linkedin.com/",
  ])("is off on %s", (url) => expect(siteOf(url)).toEqual({ kind: "off" }));

  it.each([
    ["https://boards.greenhouse.io/a/jobs/1", "greenhouse"],
    ["https://job-boards.eu.greenhouse.io/a/jobs/1", "greenhouse"],
    ["https://job-boards.greenhouse.io/embed/job_app?for=a&token=1", "greenhouse"],
    ["https://jobs.lever.co/a/b/apply", "lever"],
    ["https://jobs.eu.lever.co/a/b", "lever"],
    ["https://docs.google.com/forms/d/e/1FAx/viewform?usp=sf_link", "google-forms"],
    ["https://docs.google.com/forms/u/0/d/e/1FAx/formResponse", "google-forms"],
  ])("supports %s", (url, platform) => expect(siteOf(url)).toEqual({ kind: "form", platform }));

  it.each([
    "https://notlinkedin.example/",
    "https://docs.google.com/document/d/1/edit",
    "https://docs.google.com/forms/d/1FAx/edit",
    "https://jobs.lever.co.evil.example/a/b/apply",
    "https://evil.example/boards.greenhouse.io/",
    "http://boards.greenhouse.io/a/jobs/1",
    "chrome://extensions",
    undefined,
  ])("does not support %s", (url) => expect(siteOf(url)).toEqual({ kind: "unsupported" }));

  it("looks for a frame only where the address says there is a Greenhouse job", () => {
    expect(siteOf("https://tern.example/careers?gh_jid=12")).toEqual({ kind: "maybe-embedded" });
  });
});

it.each([
  ["https://docs.google.com/forms/u/1/d/e/1FAx/formResponse?entry.1=me#x", "https://docs.google.com/forms/d/e/1FAx/viewform"],
  ["https://jobs.lever.co/osprey/0a/apply?lever-source=x", "https://jobs.lever.co/osprey/0a"],
  ["https://jobs.lever.co/osprey/0a/thanks", "https://jobs.lever.co/osprey/0a"],
  ["https://boards.greenhouse.io/a/jobs/1/confirmation?gh_src=x", "https://boards.greenhouse.io/a/jobs/1"],
  ["https://boards.greenhouse.io/embed/job_app?for=a&token=1&gh_src=x", "https://boards.greenhouse.io/embed/job_app?for=a&token=1"],
  ["https://tern.example/jobs?gh_jid=12&utm_source=x#apply", "https://tern.example/jobs?gh_jid=12"],
])("records %s as %s", (from, to) => expect(recordAddress(from)).toBe(to));

it("knows the pages shown after sending", () => {
  expect(isAfterSending("https://boards.greenhouse.io/a/jobs/1/confirmation")).toBe(true);
  expect(isAfterSending("https://jobs.lever.co/osprey/0a/thanks")).toBe(true);
  expect(isAfterSending("https://jobs.lever.co/osprey/0a/apply")).toBe(false);
  // Also the address of a form's second page.
  expect(isAfterSending("https://docs.google.com/forms/d/e/1FAx/formResponse")).toBe(false);
});

it("reads the role and organisation from titles", () => {
  expect(fromTitle("greenhouse", "Job Application for Analyst at Large at Heron")).toEqual({
    role: "Analyst at Large",
    organisation: "Heron",
  });
  expect(fromTitle("lever", "Osprey - Backend Engineer - Intern")).toEqual({
    role: "Backend Engineer - Intern",
    organisation: "Osprey",
  });
  expect(fromTitle("google-forms", "Research Intern")).toEqual({ role: "Research Intern", organisation: "" });
  expect(fromTitle("lever", undefined)).toEqual({ role: "", organisation: "" });
});

describe("resume suggestion", () => {
  it("explains a better fit", () => {
    const found = suggestResume(RESUMES, "Machine Learning Intern");
    expect(found?.resume.label).toBe("ML resume");
    expect(found?.reason).toContain("machine learning");
  });

  it("stays quiet without a reason", () => {
    expect(suggestResume(RESUMES, "Marketing Intern")).toBeNull();
    expect(suggestResume([], "ML Intern")).toBeNull();
    const twins = [...RESUMES, { ...RESUMES[1]!, id: "3", label: "AI resume" }];
    expect(suggestResume(twins, "ML Intern")).toBeNull();
    const already = RESUMES.map((resume) => ({ ...resume, is_default: resume.label === "ML resume" }));
    expect(suggestResume(already, "ML Intern")).toBeNull();
  });
});

it("finds an option only when one alone fits", () => {
  expect(findOption(["India+91", "Indonesia+62"], "India")).toBe(0);
  expect(findOption(["India (+91)", "India (+91)"], "India")).toBe(-1);
  expect(findOption(["Yes", "No"], "Maybe")).toBe(-1);
  expect(findOption(["Yes, I will", "No"], "Yes")).toBe(-1);
});
