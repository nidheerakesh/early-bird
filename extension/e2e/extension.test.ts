import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import type { Page } from "playwright";
import { afterAll, beforeAll, expect, it } from "vitest";
import { EMAIL, RESUMES } from "../test/people";
import { PASSWORD, Popup, RESUME_TEXT, startWorld, TOKEN, type World } from "./harness";

const GREENHOUSE = "https://job-boards.greenhouse.io/ternlabs/jobs/4000001";
const LEVER = "https://jobs.lever.co/osprey/0a0a0a0a-0000-4000-8000-000000000001/apply";
const GOOGLE = "https://docs.google.com/forms/d/e/1FAIpQLSexample/viewform?usp=sf_link";

let world: World;
let page: Page;

beforeAll(async () => {
  world = await startWorld();
  page = world.context.pages()[0] ?? (await world.context.newPage());
});
afterAll(() => world?.close());

async function open(url: string): Promise<Popup> {
  await page.goto(url);
  // Counts attempts to send the form, whichever way they come about.
  await page.evaluate(() => {
    const state = window as unknown as { attempts: number };
    state.attempts = 0;
    addEventListener("submit", () => state.attempts++, true);
    addEventListener("formdata", () => state.attempts++, true);
    addEventListener("keydown", () => state.attempts++, true);
    addEventListener(
      "click",
      ({ target }) => (target as Element).closest("button, a, [role=button]") && state.attempts++,
      true,
    );
    for (const name of ["submit", "requestSubmit"] as const) {
      HTMLFormElement.prototype[name] = () => void state.attempts++;
    }
  });
  return Popup.open(world, page);
}

async function neverSent(url: string): Promise<void> {
  expect(await page.evaluate(() => (window as unknown as { attempts: number }).attempts)).toBe(0);
  expect(page.url()).toBe(url);
  expect(world.sent).toEqual([]);
}

async function shoot(name: string): Promise<void> {
  if (process.env["SHOTS"]) await page.screenshot({ path: join(process.env["SHOTS"], `${name}.png`), fullPage: true });
}

const fill = async (popup: Popup) => {
  await popup.click("#fill");
  await popup.until("!!document.querySelector('#result')", 30_000);
};

it("connects and signs in", async () => {
  const popup = await open(GREENHOUSE);
  await popup.shot("1-connect");
  await popup.type("#address", "http://openings.example");
  await popup.click("#connect");
  await popup.until("!!document.querySelector('#problem')");
  expect(await popup.text()).toContain("must start with https://");
  await popup.type("#address", "openings.example");
  await popup.click("#connect");
  await popup.until("!!document.querySelector('#password')");
  await popup.type("#email", EMAIL);
  await popup.type("#password", "wrong");
  await popup.click("#sign-in");
  await popup.until("!!document.querySelector('#problem')");
  expect(await popup.text()).toContain("Wrong email or password");
  await popup.shot("2-sign-in");
  await popup.type("#password", PASSWORD);
  await popup.click("#sign-in");
  await popup.until("!!document.querySelector('#fill')");
  await popup.shot("3-ready");
});

it("fills a newer Greenhouse form, resume and all", async () => {
  const popup = await open(GREENHOUSE);
  await popup.until("!!document.querySelector('#suggestion')");
  expect(await popup.run("document.querySelector('#resume').value")).toBe(RESUMES[0]!.id);
  await popup.click("#use-suggestion");
  await fill(popup);
  expect(await page.evaluate(() => (window as any).formState)).toEqual({
    first_name: "Asha",
    last_name: "Varma",
    email: EMAIL,
    country: "India+91",
    phone: "+91 90000 00001",
    resume: { name: "asha-varma-ml.pdf", size: RESUME_TEXT.length, type: "application/pdf" },
    question_101: "linkedin.example/in/asha",
    question_103: "Yes",
  });
  expect(await popup.text()).toContain("Your resume is attached.");
  await popup.shot("4-filled");
  await shoot("page-greenhouse");
  await neverSent(GREENHOUSE);

  await popup.click("#clear");
  await page.waitForFunction(() => !document.querySelector("[data-form-help]"));
});

it("records an application only when the user says so", async () => {
  const before = world.seen.filter(({ path }) => path.endsWith("record-submission")).length;
  expect(before).toBe(0);
  // The page people land on after sending.
  const popup = await open(`${GREENHOUSE}/confirmation`);
  expect(await popup.run("!!document.querySelector('#fill')")).toBe(false);
  await popup.click("#submitted");
  await popup.shot("5-record");
  expect(await popup.run("document.querySelector('#role').value")).toBe("Machine Learning Intern");
  await popup.type("#organisation", "Tern Labs India");
  await popup.click("#record");
  await popup.until("document.body.innerText.includes('Recorded:')");
  const { body } = world.seen.findLast(({ path }) => path.endsWith("record-submission"))!;
  expect(JSON.parse(body)).toEqual({
    url: GREENHOUSE,
    organisation: "Tern Labs India",
    role: "Machine Learning Intern",
    resume_id: RESUMES[1]!.id,
  });
});

it("fills a Lever form and leaves the rest to the user", async () => {
  const popup = await open(LEVER);
  await page.fill("[name=phone]", "typed by hand");
  await fill(popup);
  expect(await page.inputValue("[name=name]")).toBe("Asha Varma");
  expect(await page.inputValue("[name=phone]")).toBe("typed by hand");
  expect(await page.inputValue("[name=location]")).toBe("");
  expect(await page.innerText("li:has([name=org]) [data-form-help]")).toContain("filled in meanwhile");
  expect(await page.isChecked('[name="cards[c1][field0]"][value=Yes]')).toBe(true);
  expect(await page.isChecked('[name="consent[marketing]"]')).toBe(false);
  expect(await page.evaluate(() => document.querySelector<HTMLInputElement>("[name=resume]")!.files![0]!.name)).toBe("asha-varma.pdf");
  await popup.shot("6-lever");
  await shoot("page-lever");
  await neverSent(LEVER);
});

it("fills a Google Form, and offers the resume because the page takes files only from a person", async () => {
  const popup = await open(GOOGLE);
  await fill(popup);
  expect(await page.inputValue('[name="entry.1002"]')).toBe("Asha Varma");
  expect(await page.inputValue('[name="entry.1006"]')).toBe("Yes");
  expect(await page.inputValue('[name="entry.1007"]')).toBe("Computer Science");
  expect(await page.evaluate(() => (window as any).pressed)).toEqual([]);
  await popup.click("#get-resume");
  await popup.until("!!document.querySelector('#save-resume')");
  expect(await popup.run("document.querySelector('#save-resume').download")).toBe("asha-varma.pdf");
  await popup.shot("7-google");
  await world.browser.send("Browser.setDownloadBehavior", { behavior: "allow", downloadPath: world.downloads });
  await popup.click("#save-resume");
  await expect.poll(() => readdirSync(world.downloads)).toEqual(["asha-varma.pdf"]);
  expect(readFileSync(join(world.downloads, "asha-varma.pdf"), "utf8")).toBe(RESUME_TEXT);
  await shoot("page-google");
  await neverSent(GOOGLE);
});

it("fills a Greenhouse form inside a company's own page", async () => {
  const url = "https://tern.example/careers?gh_jid=12";
  const popup = await open(url);
  await popup.shot("8-embedded");
  await fill(popup);
  const frame = page.frames().find((item) => item.url().includes("greenhouse"))!;
  expect(await frame.inputValue("#first_name")).toBe("Asha");
  expect(await page.locator("[data-form-help]").count()).toBe(0);
  await neverSent(url);
});

it("is off on LinkedIn", async () => {
  const popup = await open("https://www.linkedin.com/jobs/view/1?gh_jid=1");
  expect(await popup.text()).toContain("Off on LinkedIn");
  expect(await popup.run("!!document.querySelector('#fill')")).toBe(false);
  await popup.shot("9-linkedin");
});

it("says when a site is not supported", async () => {
  const popup = await open("https://shop.example/");
  expect(await popup.text()).toContain("This site is not supported yet");
  await popup.shot("10-unsupported");
});

it("keeps the token away from scripts in pages", async () => {
  const popup = await open(LEVER);
  const read = await popup.run<string>(`(async () => {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    const [frame] = await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      func: async () => {
        try { return JSON.stringify(await chrome.storage.local.get(null)); }
        catch (error) { return "refused: " + error.message; }
      },
    });
    return frame.result;
  })()`);
  expect(read).toContain("refused");
  expect(await popup.run("chrome.storage.local.get('token').then(({ token }) => token)")).toBe(TOKEN);
});

it("cannot reach a page without a click on its button", async () => {
  await open(LEVER);
  const other = await world.context.newPage();
  await other.goto("https://jobs.lever.co/osprey/other/apply");
  const worker = world.context.serviceWorkers()[0]!;
  const outcome = await worker.evaluate(async () => {
    const tabs = await chrome.tabs.query({});
    return Promise.all(
      tabs.map((tab) =>
        chrome.scripting
          .executeScript({ target: { tabId: tab.id! }, func: () => location.href })
          .then(([frame]) => frame?.result ?? "", () => "refused"),
      ),
    );
  });
  // The first tab was opened with the button, the second was not.
  expect(outcome).toEqual([LEVER, "refused"]);
  await other.close();
});

it("signs out", async () => {
  const popup = await open(LEVER);
  await popup.click("#sign-out");
  await popup.until("!!document.querySelector('#password')");
  expect(world.seen.at(-1)).toMatchObject({ path: "/api/auth/signout", authorization: `Bearer ${TOKEN}` });
  expect(await popup.run("chrome.storage.local.get(null).then((all) => Object.keys(all).sort().join())")).toBe("emailHint,server");
  expect(world.seen.every(({ path }) => path.startsWith("/api/"))).toBe(true);
});
