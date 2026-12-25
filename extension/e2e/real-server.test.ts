/**
 * The same way through, against the real server. It needs one that is running, with a user who has
 * a profile and a resume:
 *
 *   E2E_SERVER=http://127.0.0.1:8195 E2E_EMAIL=… E2E_PASSWORD=… npm run e2e
 */
import type { Page } from "playwright";
import { afterAll, beforeAll, describe, expect, it } from "vitest";
import { Popup, SERVER, startWorld, type World } from "./harness";

const server = process.env["E2E_SERVER"] ?? "";
const email = process.env["E2E_EMAIL"] ?? "";
const password = process.env["E2E_PASSWORD"] ?? "";
const FORM = "https://job-boards.greenhouse.io/ternlabs/jobs/4000009";

/** Asks the server directly, as the desktop app would. */
async function api<T>(path: string, token = "", body?: object): Promise<T> {
  const response = await fetch(new URL(path, server), {
    ...(body ? { method: "POST", body: JSON.stringify(body) } : {}),
    headers: { "content-type": "application/json", ...(token ? { authorization: `Bearer ${token}` } : {}) },
  });
  expect(response.ok, `${path} answered ${response.status}`).toBe(true);
  return (await response.json()) as T;
}

describe.skipIf(!server)("with the real server", () => {
  let world: World;
  let page: Page;
  beforeAll(async () => {
    world = await startWorld(server);
    page = world.context.pages()[0] ?? (await world.context.newPage());
  });
  afterAll(() => world?.close());

  it("signs in, fills, attaches the resume and records the application as applied", async () => {
    const { token } = await api<{ token: string }>("/api/auth/signin", "", {
      email,
      password,
      client: "desktop",
      label: "",
    });
    type Application = {
      id: string;
      organisation: string;
      role: string;
      status: string;
      applied_on: string | null;
      resume_id: string | null;
    };
    const mine = () => api<Application[]>("/api/applications", token);
    const [resume] = await api<{ id: string; filename: string; size: number }[]>("/api/resumes", token);
    const profile = await api<{ contact: { first_name: string } }>("/api/profile", token);
    const before = (await mine()).length;

    await page.goto(FORM);
    const popup = await Popup.open(world, page);
    await popup.type("#address", SERVER);
    await popup.click("#connect");
    await popup.until("!!document.querySelector('#password')");
    await popup.type("#email", email);
    await popup.type("#password", password);
    await popup.click("#sign-in");
    await popup.until("!!document.querySelector('#fill')");
    await popup.click("#fill");
    await popup.until("!!document.querySelector('#result')", 30_000);
    expect(await popup.text()).toContain("Your resume is attached.");
    expect(await page.evaluate(() => (window as any).formState)).toMatchObject({
      first_name: profile.contact.first_name,
      email,
      resume: { name: resume!.filename, size: resume!.size },
    });
    expect(await mine()).toHaveLength(before);
    expect(world.sent).toEqual([]);

    await popup.click("#submitted");
    await popup.click("#record");
    await popup.until("document.body.innerText.includes('Recorded:')");
    const recorded = (await mine()).filter(({ organisation }) => organisation === "Tern Labs");
    expect(recorded).toHaveLength(1);
    expect(recorded[0]).toMatchObject({
      role: "Machine Learning Intern",
      status: "applied",
      resume_id: resume!.id,
    });
    expect(recorded[0]!.applied_on).toMatch(/^\d{4}-\d{2}-\d{2}$/);

    await popup.click("#sign-out");
    await popup.until("!!document.querySelector('#password')");
  });
});
