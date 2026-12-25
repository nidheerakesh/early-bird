import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Reply } from "../src/shared/types";
import { type FakeChrome, fakeChrome } from "./fake-chrome";
import { EMAIL, PROFILE, RESUMES } from "./people";

// Made fresh for each run, so nothing here looks like a real password.
const PASSWORD = crypto.randomUUID();
const TOKEN = crypto.randomUUID();

const SERVER = "https://openings.example";
const POPUP = { id: "extension-id", url: "chrome-extension://extension-id/popup.html" };
const HEALTH = { name: "x", version: "1", allowed_email_domain: "college.example", alerts_available: false };

const EMPTY_FIELD = {
  key: "q0",
  kind: "text",
  label: "Name",
  section: "",
  inputType: "text",
  name: "",
  id: "",
  autocomplete: "",
  accept: "",
  options: [],
  required: true,
  state: "empty",
};

let chromeNow: FakeChrome;
let requests: { url: string; init: RequestInit }[];
let respond: (path: string) => Response | Promise<Response>;

beforeEach(async () => {
  vi.resetModules();
  chromeNow = fakeChrome();
  requests = [];
  respond = () => Response.json({});
  vi.stubGlobal("chrome", chromeNow);
  vi.stubGlobal("fetch", async (url: URL, init: RequestInit) => {
    requests.push({ url: url.href, init });
    return respond(url.pathname);
  });
  await import("../src/background/index");
});

function ask(name: string, input: object, sender: object = POPUP): Promise<Reply<any>> | "ignored" {
  let answered!: (value: Reply<any>) => void;
  const reply = new Promise<Reply<any>>((resolve) => (answered = resolve));
  const takes = chromeNow.listeners.map((listen) => listen({ name, input }, sender, answered as never));
  return takes.includes(true) ? reply : "ignored";
}

async function signIn(): Promise<void> {
  chromeNow.allowed.add(`${SERVER}/*`);
  respond = (path) =>
    Response.json(path === "/api/health" ? HEALTH : { token: TOKEN, user: { email: EMAIL } });
  expect(await ask("setServer", { address: SERVER })).toMatchObject({ ok: true });
  expect(await ask("signIn", { email: EMAIL, password: PASSWORD })).toMatchObject({ ok: true });
  requests = [];
}

const bearer = (init: RequestInit) => (init.headers as Record<string, string>)["Authorization"];

describe("who may ask", () => {
  it.each([
    ["a script in a page", { id: "extension-id", url: "https://jobs.lever.co/a/b", tab: { id: 1 } }],
    ["another extension", { id: "other", url: "chrome-extension://other/popup.html" }],
    ["a page that copies the address", { id: "extension-id", url: "https://x.example/chrome-extension://extension-id/popup.html" }],
    ["nobody in particular", {}],
  ])("ignores %s", async (_who, sender) => {
    await signIn();
    expect(ask("state", { tabId: 1 }, sender)).toBe("ignored");
    expect(ask("resumes", {}, sender)).toBe("ignored");
  });

  it("ignores requests it does not know", () => {
    expect(ask("constructor", {})).toBe("ignored");
    expect(ask("token", {})).toBe("ignored");
  });
});

describe("the server", () => {
  it("is used only over HTTPS and with the user's permission", async () => {
    expect(await ask("setServer", { address: "http://openings.example" })).toMatchObject({ ok: false });
    expect(await ask("setServer", { address: "http://localhost:8000" })).toMatchObject({ ok: false });
    expect(await ask("setServer", { address: SERVER })).toMatchObject({ ok: false });
    expect(requests).toEqual([]);
  });

  it("has to be the right kind of server", async () => {
    chromeNow.allowed.add(`${SERVER}/*`);
    respond = () => new Response("<h1>Hello</h1>");
    expect(await ask("setServer", { address: SERVER })).toMatchObject({ ok: false });
    respond = () => new Response("no", { status: 404 });
    expect(await ask("setServer", { address: SERVER })).toMatchObject({ ok: false });
    expect(chromeNow.storage.local.data).toEqual({});
  });

  it("gets the sign-in as the extension, never through a redirect or with cookies", async () => {
    chromeNow.allowed.add(`${SERVER}/*`);
    respond = () => Response.json(HEALTH);
    await ask("setServer", { address: SERVER });
    respond = () => Response.json({ token: TOKEN, user: { email: EMAIL } });
    await ask("signIn", { email: ` ${EMAIL} `, password: PASSWORD });
    const { url, init } = requests.at(-1)!;
    expect(url).toBe(`${SERVER}/api/auth/signin`);
    expect(init).toMatchObject({ redirect: "error", credentials: "omit", method: "POST" });
    expect(JSON.parse(init.body as string)).toEqual({
      email: EMAIL,
      password: PASSWORD,
      client: "extension",
      label: "Chrome on Linux",
    });
  });

  it("is the only place the token goes, and changing it forgets the token", async () => {
    await signIn();
    respond = () => Response.json(RESUMES);
    await ask("resumes", {});
    expect(requests.every(({ url }) => url.startsWith(`${SERVER}/api/`))).toBe(true);
    expect(bearer(requests[0]!.init)).toBe(`Bearer ${TOKEN}`);

    await ask("forgetServer", {});
    expect(chromeNow.storage.local.data).toEqual({});
    expect(chromeNow.allowed.size).toBe(0);
  });

  it("shows the server's own words, but not its failures", async () => {
    await signIn();
    respond = () => Response.json({ detail: "Too many tries. Wait a minute." }, { status: 429 });
    expect(await ask("resumes", {})).toMatchObject({ message: "Too many tries. Wait a minute." });
    respond = () => Response.json({ detail: "Traceback" }, { status: 500 });
    expect(await ask("resumes", {})).not.toMatchObject({ message: "Traceback" });
    respond = () => Promise.reject(new TypeError("Failed to fetch"));
    expect(await ask("resumes", {})).toMatchObject({ ok: false, message: expect.stringContaining("cannot be reached") });
  });
});

describe("the token", () => {
  it("is written only after storage is closed to pages", async () => {
    await signIn();
    const first = chromeNow.log.findIndex((entry) => entry.endsWith(".set"));
    expect(chromeNow.log.slice(0, first)).toEqual(
      expect.arrayContaining(["local.TRUSTED_CONTEXTS", "session.TRUSTED_CONTEXTS"]),
    );
  });

  it("is never given to the popup", async () => {
    await signIn();
    expect(JSON.stringify(await ask("state", { tabId: 1 }))).not.toContain(TOKEN);
  });

  it("is dropped when the server says the sign-in has ended", async () => {
    await signIn();
    respond = () => Response.json({ detail: "x" }, { status: 401 });
    expect(await ask("resumes", {})).toMatchObject({ ok: false, signedOut: true });
    expect(chromeNow.storage.local.data).toMatchObject({ server: SERVER });
    expect(chromeNow.storage.local.data["token"]).toBeUndefined();
  });

  it("is dropped on sign-out even when the server cannot be reached", async () => {
    await signIn();
    respond = () => Promise.reject(new TypeError());
    expect(await ask("signOut", {})).toMatchObject({ ok: true });
    expect(chromeNow.storage.local.data["token"]).toBeUndefined();
  });
});

describe("pages", () => {
  it.each(["https://www.linkedin.com/jobs/view/1?gh_jid=2", "https://linkedin.com/", "https://de.linkedin.com/x"])(
    "puts nothing into %s",
    async (url) => {
      await signIn();
      chromeNow.tab = { id: 1, url, title: "Job Application for X at Y" };
      expect(await ask("state", { tabId: 1 })).toMatchObject({ value: { tab: { kind: "off" } } });
      expect(await ask("fill", { tabId: 1, resumeId: null })).toMatchObject({ ok: false });
      await ask("clear", { tabId: 1 });
      expect(chromeNow.scripting.executeScript).not.toHaveBeenCalled();
      expect(chromeNow.scripting.insertCSS).not.toHaveBeenCalled();
    },
  );

  it("puts nothing into a page it does not support", async () => {
    await signIn();
    chromeNow.tab = { id: 1, url: "https://shop.example/", title: "" };
    expect(await ask("state", { tabId: 1 })).toMatchObject({ value: { tab: { kind: "unsupported" } } });
    expect(await ask("fill", { tabId: 1, resumeId: null })).toMatchObject({ ok: false });
    expect(chromeNow.scripting.executeScript).not.toHaveBeenCalled();
  });

  it("believes only Greenhouse's own addresses about frames", async () => {
    await signIn();
    chromeNow.tab = { id: 1, url: "https://tern.example/careers?gh_jid=12", title: "" };
    const frames = ["https://ads.example/", "https://www.linkedin.com/embed", "https://boards.greenhouse.io.evil.example/"];
    chromeNow.scripting.executeScript.mockResolvedValue([{ result: frames }]);
    expect(await ask("state", { tabId: 1 })).toMatchObject({ value: { tab: { kind: "unsupported" } } });
    frames.push("https://job-boards.greenhouse.io/embed/job_app?for=tern&token=12");
    expect(await ask("state", { tabId: 1 })).toMatchObject({
      value: { tab: { kind: "embedded", frames: ["https://job-boards.greenhouse.io"] } },
    });
  });
});

describe("recording", () => {
  it("sends only what the server accepts, with the posting's own address", async () => {
    await signIn();
    const input = {
      url: "https://jobs.lever.co/osprey/0a/apply?x=1",
      organisation: " Osprey ",
      role: "Intern",
      resumeId: RESUMES[0]!.id,
    };
    expect(await ask("record", input)).toMatchObject({ ok: true });
    expect(requests[0]!.url).toBe(`${SERVER}/api/applications/record-submission`);
    expect(JSON.parse(requests[0]!.init.body as string)).toEqual({
      url: "https://jobs.lever.co/osprey/0a",
      organisation: "Osprey",
      role: "Intern",
      resume_id: RESUMES[0]!.id,
    });
  });

  it("needs an organisation and a role", async () => {
    await signIn();
    const input = { url: "https://jobs.lever.co/osprey/0a", organisation: " ", role: "x", resumeId: null };
    expect(await ask("record", input)).toMatchObject({ ok: false });
    expect(requests).toEqual([]);
  });

  it("remembers the resume from the page of the form that took it", async () => {
    await signIn();
    chromeNow.tab = { id: 1, url: "https://docs.google.com/forms/d/e/1FAx/viewform", title: "Intern" };
    respond = (path) => Response.json(path === "/api/resumes" ? RESUMES : PROFILE);
    const file = { ...EMPTY_FIELD, kind: "file-button", label: "Upload your resume" };
    const fillPage = (field: object) => {
      // Once for the address, once for the script, then the page's questions and its results.
      for (const result of [
        chromeNow.tab.url,
        null,
        { platform: "google-forms", fields: [field], role: "", organisation: "", attached: false },
        [{ key: "q0", label: "", status: "look", note: "" }],
      ]) {
        chromeNow.scripting.executeScript.mockResolvedValueOnce([{ result, documentId: "d" } as object]);
      }
      return ask("fill", { tabId: 1, resumeId: RESUMES[1]!.id });
    };
    const pending = async () => ((await ask("state", { tabId: 1 })) as { value: any }).value.pending.resumeId;

    expect(await fillPage(EMPTY_FIELD)).toMatchObject({ value: { resume: "no-field" } });
    expect(await pending()).toBeNull();
    expect(await fillPage(file)).toMatchObject({ value: { resume: "by-hand" } });
    expect(await pending()).toBe(RESUMES[1]!.id);
    await fillPage(EMPTY_FIELD);
    expect(await pending()).toBe(RESUMES[1]!.id);
  });
});
