import { describe, expect, it } from "vitest";
import { savedDetails } from "../src/background/details";
import { isResumeQuestion, matchDetail, planForm } from "../src/background/matcher";
import type { Platform } from "../src/shared/sites";
import type { Field, Profile, Step } from "../src/shared/types";
import { EMAIL, PROFILE } from "./people";

function field(label: string, more: Partial<Field> = {}): Field {
  return {
    key: "q0",
    kind: "text",
    label,
    section: "",
    inputType: "text",
    name: "",
    id: "",
    autocomplete: "",
    accept: "",
    options: [],
    required: true,
    state: "empty",
    ...more,
  };
}

function step(asked: Field, profile: Profile = PROFILE, platform: Platform = "google-forms"): Step {
  return planForm(
    { platform, fields: [asked], role: "", organisation: "", attached: false },
    profile,
    EMAIL,
  )[0]!;
}

describe("matching a field to a saved detail", () => {
  it.each([
    ["First Name", "firstName"],
    ["Surname", "lastName"],
    ["Name", "fullName"],
    ["What is your email address?", "email"],
    ["Please enter your phone number", "phone"],
    ["Mobile No.", "phone"],
    ["Phone (with country code)", "phone"],
    ["LinkedIn profile URL", "linkedin"],
    ["Year of passing", "graduationYear"],
    ["CGPA (out of 10)", "cpi"],
    ["College/University name", "college"],
    ["Current semester", "semester"],
  ])("is certain about %s", (label, detail) => {
    expect(matchDetail("google-forms", field(label))).toEqual({ detail, certain: true });
  });

  it.each([
    "College email",
    "Alternate phone number",
    "WhatsApp number",
    "Preferred first name",
    "Email (institute ID)",
    "GPA",
    "Graduation date",
    "LinkedIn or portfolio link",
  ])("only points at a detail for %s", (label) => {
    expect(matchDetail("google-forms", field(label))?.certain).toBe(false);
    expect(step(field(label)).values).toBeUndefined();
    expect(step(field(label)).status).toBe("look");
  });

  it.each([
    "Father's name",
    "Emergency contact number",
    "Reference email",
    "Team name",
    "Company name",
    "GitHub link of your project",
    "Middle name",
    "Previous college",
  ])("never offers the user's own details for %s", (label) => {
    expect(matchDetail("google-forms", field(label))).toBeNull();
    expect(step(field(label)).values).toBeUndefined();
  });

  it("uses what the page says about a field when the label agrees", () => {
    const tel = { autocomplete: "section-a tel" };
    expect(matchDetail("lever", field("Your phone, please", tel))?.certain).toBe(true);
    expect(matchDetail("lever", field("Alternate phone", tel))?.certain).toBe(false);
    expect(matchDetail("lever", field("", { name: "urls[GitHub]" }))).toEqual({
      detail: "github",
      certain: true,
    });
  });

  it("is not certain when the signs disagree", () => {
    const odd = field("Email", { autocomplete: "tel" });
    expect(matchDetail("lever", odd)?.certain).toBe(false);
  });

  it("says what is missing instead of making it up", () => {
    expect(step(field("Portfolio URL"))).toMatchObject({ status: "missing" });
    expect(step(field("Portfolio URL", { required: false }))).toMatchObject({ status: "optional" });
    expect(step(field("Portfolio URL")).values).toBeUndefined();
  });

  it("does not put a CPI out of 10 on another scale", () => {
    expect(step(field("CGPA (out of 4)")).values).toBeUndefined();
    expect(step(field("CGPA (in percentage)")).values).toBeUndefined();
  });

  it("asks the user to check a number without the country code the form wants", () => {
    const profile = { ...PROFILE, contact: { ...PROFILE.contact, phone: "9000000001" } };
    expect(step(field("Phone number (with country code)"), profile)).toMatchObject({
      status: "look",
      values: ["9000000001"],
    });
  });

  it("adds https:// only where the field takes nothing else", () => {
    expect(step(field("LinkedIn", { inputType: "url" })).values).toEqual([
      "https://linkedin.example/in/asha",
    ]);
    expect(step(field("LinkedIn")).values).toEqual(["linkedin.example/in/asha"]);
  });

  it("leaves what the user typed", () => {
    expect(step(field("Email", { state: "theirs" }))).toMatchObject({ status: "kept" });
    expect(step(field("Email", { state: "theirs" })).values).toBeUndefined();
  });
});

describe("choices", () => {
  it("takes only an option that says the same", () => {
    const options = ["Select…", "India (+91)", "Indonesia (+62)"];
    expect(step(field("Country", { kind: "select", options })).values).toEqual(["India (+91)"]);
    const other = ["Select…", "Iceland"];
    expect(step(field("Country", { kind: "select", options: other }))).toMatchObject({
      status: "look",
    });
  });

  it("ticks several boxes only if every saved part is there", () => {
    const languages = "Which languages do you know?";
    const boxes = (options: string[]) => step(field(languages, { kind: "checkboxes", options }));
    expect(boxes(["Python", "Go", "Rust"]).values).toEqual(["Python", "Rust"]);
    expect(boxes(["Python", "Go"]).values).toBeUndefined();
  });
});

describe("questions only the user may answer", () => {
  it.each([
    "Gender",
    "Race/Ethnicity",
    "Are you a veteran?",
    "Do you have a disability?",
    "Date of birth",
    "Age",
    "Caste category",
    "Category",
    "Pronouns",
    "Nationality",
    "I agree to the terms and conditions",
    "Do you consent to data processing?",
    "Declaration",
    "Signature",
    "Password",
    "One-time password",
    "Enter the captcha",
    "g-recaptcha-response",
    "Type your full name to certify the above",
  ])("never fills %s, even with a saved answer", (label) => {
    const profile = { ...PROFILE, answers: [{ question: label, answer: "saved" }] };
    expect(step(field(label), profile)).toMatchObject({ status: "yours" });
    expect(step(field(label), profile).values).toBeUndefined();
  });

  it("knows them by their names, sections and options too", () => {
    expect(step(field("Email", { name: "consent[marketing]" })).status).toBe("yours");
    expect(step(field("Your answer", { section: "Voluntary Self-Identification" })).status).toBe("yours");
    expect(step(field("Name", { section: "Declaration" })).status).toBe("yours");
    const options = ["A", "B", "Prefer not to say"];
    expect(step(field("Choose one", { kind: "radio", options })).status).toBe("yours");
  });

  it("never ticks a box that stands alone", () => {
    expect(step(field("Remote", { kind: "tick", options: ["Remote"] })).status).toBe("yours");
  });

  it("does not mistake ordinary questions for them", () => {
    expect(step(field("Are you legally authorized to work in India?")).values).toEqual(["Yes"]);
    expect(step(field("Which languages do you know?")).status).toBe("filled");
  });
});

describe("saved answers", () => {
  const ask = (label: string, answers = PROFILE.answers) => step(field(label), { ...PROFILE, answers });

  it("fills the same question", () => {
    expect(ask("Can you join in person?")).toMatchObject({ status: "filled", values: ["Yes"] });
    expect(ask("CAN YOU JOIN, IN PERSON")).toMatchObject({ status: "filled" });
  });

  it("marks a nearly equal question to be checked", () => {
    expect(ask("Please briefly describe a project that you are proud of")).toMatchObject({
      status: "look",
      values: ["A bus timetable app.\nIt has 40 users."],
    });
  });

  it.each([
    ["Why do you want to work at Tern Labs?", "Why do you want to work at Globex?"],
    ["Can you start in June 2027?", "Can you start in June 2026?"],
    ["Are you not willing to relocate?", "Are you willing to relocate?"],
    ["Are you eligible for this programme?", "Are you ineligible for this programme?"],
  ])("does not fill %s from %s", (asked, question) => {
    expect(ask(asked, [{ question, answer: "saved" }]).values).toBeUndefined();
  });

  it("does not choose between two different answers", () => {
    const answers = [
      { question: "Notice period?", answer: "None" },
      { question: "Notice period", answer: "30 days" },
    ];
    expect(ask("Notice period", answers).values).toBeUndefined();
  });

  it("matches questions in other scripts", () => {
    const answers = [{ question: "നിങ്ങളുടെ ലക്ഷ്യം?", answer: "പഠനം" }];
    expect(ask("നിങ്ങളുടെ ലക്ഷ്യം", answers).values).toEqual(["പഠനം"]);
  });
});

describe("saved details", () => {
  it("falls back to the sign-in email", () => {
    expect(savedDetails(PROFILE, EMAIL).email.value).toBe(EMAIL);
  });

  it("uses the latest course, and says so when that is unclear", () => {
    expect(savedDetails(PROFILE, EMAIL).college).toEqual({ value: "Example Institute of Technology" });
    const unclear = PROFILE.education.map((entry) => ({ ...entry, end_year: null }));
    expect(savedDetails({ ...PROFILE, education: unclear }, EMAIL).college.doubt).toBeTruthy();
  });

  it("does not pass half a name off as a full one", () => {
    const contact = { ...PROFILE.contact, last_name: "" };
    expect(step(field("Full name"), { ...PROFILE, contact })).toMatchObject({ status: "look" });
  });
});

it("tells a resume from other files", () => {
  const file = (label: string, name = "") => isResumeQuestion(field(label, { kind: "file", name }));
  expect(file("Resume/CV")).toBe(true);
  expect(file("Résumé")).toBe(true);
  expect(file("", "resume")).toBe(true);
  expect(file("Cover Letter")).toBe(false);
  expect(file("Transcript", "resume")).toBe(false);
  expect(isResumeQuestion(field("Resume"))).toBe(false);
});
