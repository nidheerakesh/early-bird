import { describe, expect, it } from "vitest";
import { ADDRESSES, type FormName, openPage } from "./page";
import { planForm } from "../src/background/matcher";
import { EMAIL, PROFILE } from "./people";

const NOTE = "[data-form-help]";

describe("a newer Greenhouse form (React)", () => {
  it("fills what is certain, and the page itself knows the values", async () => {
    const page = await openPage("greenhouse");
    const { scan } = await page.fill();
    expect(scan).toMatchObject({ role: "Machine Learning Intern", organisation: "Tern Labs" });
    // React's own state, not only what the inputs show.
    expect(page.window["formState"]).toEqual({
      first_name: "Asha",
      last_name: "Varma",
      email: "asha@college.example",
      country: "India+91",
      phone: "+91 90000 00001",
      question_101: "linkedin.example/in/asha",
      question_103: "Yes",
    });
  });

  it("points out the rest", async () => {
    const page = await openPage("greenhouse");
    await page.fill();
    expect(page.result("Preferred First Name").status).toBe("look");
    expect(page.result("Location (City)").note).toContain("Choose it from the list");
    expect(page.result("Why do you want to work at Tern Labs?").status).toBe("look");
    expect(page.result("How did you hear about this role?").status).toBe("missing");
    expect(page.result("Cover Letter").status).toBe("optional");
    expect(page.result("Gender").status).toBe("yours");
    expect(page.result(/signature/).status).toBe("yours");
    expect(page.get("#question_104").value).toBe("");
  });

  it("leaves traps for bots and other forms alone, and does not mention them", async () => {
    const page = await openPage("greenhouse");
    const { results } = await page.fill();
    expect(page.get("#question_199").value).toBe("");
    expect(page.get("[name=alert_email]").value).toBe("");
    expect(results.filter(({ label }) => label === "Email")).toHaveLength(1);
  });
});

describe("an older Greenhouse form", () => {
  it("fills fields and lists, and keeps what was typed", async () => {
    const page = await openPage("greenhouse-classic");
    const { scan } = await page.fill();
    expect(scan).toMatchObject({ role: "Data Analyst Intern", organisation: "Heron Analytics" });
    expect(page.get("#first_name").value).toBe("Asha");
    expect(page.get("#email").value).toBe("typed.already@mail.example");
    expect(page.result("Email").status).toBe("kept");
    expect(page.get("#q1").value).toBe("1");
    expect(page.get("#q2").value).toBe("");
    expect(page.result("Current semester")).toMatchObject({ status: "look" });
    expect(page.get("input[type=checkbox]").checked).toBe(false);
  });

  it("does not cut an answer that is too long", async () => {
    const page = await openPage("greenhouse-classic");
    await page.fill();
    expect(page.get("#q4").value).toBe("");
    expect(page.result("In a few words, why data?").note).toContain("20 characters");
  });
});

describe("a Lever form", () => {
  it("fills names, links and the company's own questions", async () => {
    const page = await openPage("lever");
    const { scan } = await page.fill();
    expect(scan).toMatchObject({ role: "Backend Engineer - Intern", organisation: "Osprey Systems" });
    expect(page.get("[name=name]").value).toBe("Asha Varma");
    expect(page.get('[name="urls[GitHub]"]').value).toBe("https://github.example/asha");
    expect(page.get('[name="cards[c1][field0]"][value=Yes]').checked).toBe(true);
    const ticked = [...page.document.querySelectorAll<HTMLInputElement>('[name="cards[c2][field0]"]')];
    expect(ticked.filter((el) => el.checked).map((el) => el.value)).toEqual(["Python", "Rust"]);
    expect(page.get('[name="cards[c3][field0]"]').value).toBe("2027");
  });

  it("leaves the location, consent, equal opportunity and captcha to the user", async () => {
    const page = await openPage("lever");
    const { results } = await page.fill();
    expect(page.get("[name=location]").value).toBe("");
    expect(page.result("Current location").status).toBe("look");
    expect(page.get('[name="consent[marketing]"]').checked).toBe(false);
    expect(page.result("Race").status).toBe("yours");
    expect(page.get("[name=h-captcha-response]").value).toBe("");
    expect(results.some(({ label }) => /captcha/i.test(label))).toBe(false);
    expect(page.result("Resume/CV").status).toBe("missing");
  });
});

describe("a Google Form", () => {
  it("fills typed answers, choices and lists, and Google's own entries follow", async () => {
    const page = await openPage("google-form");
    await page.fill();
    const entry = (id: number) => page.get(`[name="entry.${id}"]`).value;
    expect(entry(1002)).toBe("Asha Varma");
    expect(entry(1003)).toBe("8.4");
    expect(entry(1006)).toBe("Yes");
    expect(entry(1007)).toBe("Computer Science");
    expect(entry(1005)).toContain("bus timetable");
    expect(page.result(/describe a project/)).toMatchObject({ status: "look" });
  });

  it("leaves someone else's name, declarations and personal questions empty", async () => {
    const page = await openPage("google-form");
    await page.fill();
    expect(page.get('[name="entry.1004"]').value).toBe("");
    expect(page.result("Father's Name").status).toBe("missing");
    expect(page.get("[role=checkbox]").getAttribute("aria-checked")).toBe("false");
    expect(page.result(/Declaration/).status).toBe("yours");
    expect(page.get('[data-entry="entry.1010"]').value).toBe("");
  });

  it("presses no button, not even the one for files", async () => {
    const page = await openPage("google-form");
    await page.fill();
    expect(page.window["pressed"]).toEqual([]);
    expect(page.result("Upload your resume").status).toBe("missing");
  });
});

describe("every form", () => {
  const names = Object.keys(ADDRESSES) as FormName[];

  it.each(names)("%s: is never sent", async (name) => {
    const page = await openPage(name);
    await page.fill();
    await page.fill();
    page.session.clear();
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(page.submits()).toBe(0);
  });

  it.each(names)("%s: notes say in words what is wrong, and can be cleared", async (name) => {
    const page = await openPage(name);
    await page.fill();
    const notes = [...page.document.querySelectorAll<HTMLElement>(NOTE)];
    expect(notes.length).toBeGreaterThan(2);
    for (const note of notes) {
      expect(note.textContent).toMatch(/^(Check this|Missing|Optional, left empty|For you to answer)/);
      expect(page.document.querySelector(`[aria-describedby~="${note.id}"]`)).not.toBeNull();
      expect(note.closest("label")).toBeNull();
    }
    page.session.clear();
    expect(page.document.querySelectorAll(`${NOTE}, [data-form-help-block]`)).toHaveLength(0);
    expect(page.document.querySelectorAll('[aria-describedby*="form-help"]')).toHaveLength(0);
  });

  it.each(names)("%s: a second click changes nothing and adds no second note", async (name) => {
    const page = await openPage(name);
    const first = await page.fill();
    const notes = page.document.querySelectorAll(NOTE).length;
    const second = await page.fill();
    expect(second.results).toEqual(first.results);
    expect(page.document.querySelectorAll(NOTE)).toHaveLength(notes);
  });
});

it("keeps what the user changed after the first click", async () => {
  const page = await openPage("lever");
  await page.fill();
  page.get("[name=phone]").value = "0000";
  await page.fill();
  expect(page.get("[name=phone]").value).toBe("0000");
  expect(page.result("Phone").status).toBe("kept");
});

it("keeps what the user chose while the form was being filled", async () => {
  const page = await openPage("lever");
  const scan = page.session.scan()!;
  const no = page.get('[name="cards[c1][field0]"][value=No]');
  no.checked = true;
  const results = await page.session.apply(planForm(scan, PROFILE, EMAIL), null);
  expect(no.checked).toBe(true);
  expect(results.find(({ label }) => /relocate/.test(label))).toMatchObject({ status: "kept" });
});

it("treats text from the page and the profile as text", async () => {
  const page = await openPage("lever", {
    html: `<title>x - y</title><form id="application-form">
      <div class="application-question"><div class="application-label">&lt;img src=x onerror=alert(1)&gt;</div>
      <input name="cards[a][field0]" required /></div></form>`,
  });
  const profile = {
    ...PROFILE,
    answers: [{ question: "<img src=x onerror=alert(1)>", answer: "<b>bold</b>" }],
  };
  await page.fill(profile);
  expect(page.get("input").value).toBe("<b>bold</b>");
  expect(page.document.querySelectorAll("img, b")).toHaveLength(0);
});

it.each(["https://www.linkedin.com/jobs/view/1", "https://somewhere.example/form"])(
  "does nothing on %s, even if the script gets there",
  async (address) => {
    const html = '<form id="application-form"><input name="email" type="email"></form>';
    const page = await openPage("lever", { address, html });
    expect(page.window["formHelp"]).toBeUndefined();
  },
);
