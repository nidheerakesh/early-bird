/**
 * Runs the built extension in a real Chromium, against made-up forms and a made-up server on this
 * computer. The browser is told that the platforms' addresses are here, so the extension sees the
 * real host names while nothing leaves the machine.
 */
import { execFileSync } from "node:child_process";
import { createHash, X509Certificate } from "node:crypto";
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { createServer, type Server } from "node:https";
import type { IncomingMessage, ServerResponse } from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { type BrowserContext, type CDPSession, chromium, type Page } from "playwright";
import { buildExtension } from "../build.mjs";
import { EMAIL, PROFILE, RESUMES } from "../test/people";
import { FORMS, reactForm } from "../test/page";

export const SERVER = "https://openings.example";
// Made fresh for each run, so nothing here looks like a real password.
export const PASSWORD = crypto.randomUUID();
export const TOKEN = crypto.randomUUID();
export const RESUME_TEXT = "%PDF-1.4 made up";
const PORT = Number(process.env["E2E_PORT"] ?? 8190);

export interface Seen {
  method: string;
  path: string;
  authorization: string;
  origin: string;
  body: string;
}

const form = (file: string) => readFileSync(join(FORMS, file), "utf8");

/** Hands a request on to a real server, as the HTTPS proxy in front of it does. */
async function pass(real: string, request: IncomingMessage, response: ServerResponse): Promise<void> {
  const chunks: Buffer[] = [];
  for await (const part of request) chunks.push(part as Buffer);
  const headers = { ...request.headers } as Record<string, string>;
  for (const name of ["host", "connection", "content-length"]) delete headers[name];
  const answer = await fetch(new URL(request.url ?? "/", real), {
    method: request.method ?? "GET",
    headers,
    ...(chunks.length > 0 ? { body: Buffer.concat(chunks) } : {}),
  });
  response.writeHead(answer.status, {
    "content-type": answer.headers.get("content-type") ?? "application/octet-stream",
  });
  response.end(Buffer.from(await answer.arrayBuffer()));
}

async function bodyOf(request: IncomingMessage): Promise<string> {
  let text = "";
  for await (const part of request) text += String(part);
  return text;
}

export interface World {
  context: BrowserContext;
  browser: CDPSession;
  extensionId: string;
  seen: Seen[];
  /** Requests that would have sent a form. There must never be any. */
  sent: string[];
  downloads: string;
  close: () => Promise<void>;
}

/** With `real`, the address of a running server, that one answers instead of the made-up one. */
export async function startWorld(real?: string): Promise<World> {
  const folder = mkdtempSync(join(tmpdir(), "extension-e2e-"));
  const [key, cert] = [join(folder, "key.pem"), join(folder, "cert.pem")];
  execFileSync(
    "openssl",
    ["req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", "/CN=openings.example", "-keyout", key, "-out", cert],
    { stdio: "ignore" },
  );
  const spki = createHash("sha256")
    .update(new X509Certificate(readFileSync(cert)).publicKey.export({ type: "spki", format: "der" }))
    .digest("base64");

  const react = await reactForm();
  const seen: Seen[] = [];
  const sent: string[] = [];
  const server: Server = createServer({ key: readFileSync(key), cert: readFileSync(cert) }, (request, response) => {
    void (async () => {
      const host = request.headers.host ?? "";
      const path = new URL(request.url ?? "/", `https://${host}`).pathname;
      const reply = (type: string, text: string, status = 200) =>
        response.writeHead(status, { "content-type": type }).end(text);
      const json = (value: unknown, status = 200) => reply("application/json", JSON.stringify(value), status);

      if (host === "openings.example" && real) return pass(real, request, response);
      if (host === "openings.example") {
        const authorization = request.headers.authorization ?? "";
        const body = await bodyOf(request);
        seen.push({ method: request.method ?? "", path, authorization, origin: request.headers.origin ?? "", body });
        if (path === "/api/health") {
          return json({ name: "x", version: "1", allowed_email_domain: "college.example", alerts_available: false });
        }
        if (path === "/api/auth/signin") {
          return (JSON.parse(body) as { password: string }).password === PASSWORD
            ? json({ token: TOKEN, expires_at: "2099-01-01T00:00:00Z", user: { email: EMAIL } })
            : json({ detail: "Wrong email or password" }, 401);
        }
        if (authorization !== `Bearer ${TOKEN}`) return json({ detail: "Sign in to continue" }, 401);
        if (path === "/api/auth/signout") return void response.writeHead(204).end();
        if (path === "/api/profile") return json(PROFILE);
        if (path === "/api/resumes") return json(RESUMES);
        if (/^\/api\/resumes\/[\w-]+\/file$/.test(path)) return reply("application/pdf", RESUME_TEXT);
        if (path === "/api/applications/record-submission") return json({ id: "1" });
        return json({ detail: "Not found" }, 404);
      }
      if (request.method !== "GET") sent.push(`${host}${path}`);
      if (path === "/greenhouse-app.js") return reply("text/javascript", react);
      if (path === "/lever.js" || path === "/google-form.js") return reply("text/javascript", form(path.slice(1)));
      const html = (file: string) => reply("text/html", form(file).replace('<script src="', '<script src="/'));
      if (host === "job-boards.greenhouse.io" || host === "job-boards.eu.greenhouse.io") return html("greenhouse.html");
      if (host === "boards.greenhouse.io") return html("greenhouse-classic.html");
      if (host === "jobs.lever.co") return html("lever.html");
      if (host === "docs.google.com") return html("google-form.html");
      if (host === "tern.example") {
        return reply("text/html", '<title>Careers</title><h1>Careers at Tern Labs</h1><iframe id="grnhse_iframe" style="width:700px;height:1600px" src="https://job-boards.eu.greenhouse.io/embed/job_app?for=tern&token=12"></iframe>');
      }
      return reply("text/html", '<title>A page</title><form><input type="email" name="email"></form>');
    })();
  });
  await new Promise<void>((resolve) => server.listen(PORT, "127.0.0.1", resolve));

  const downloads = join(folder, "downloads");
  mkdirSync(downloads);
  const out = join(folder, "extension");
  // Nobody can answer Chrome's permission question here, so the two places it would be about are
  // allowed from the start. The forms themselves are reached through activeTab, as for a user.
  await buildExtension({ out, hosts: [`${SERVER}/*`, "https://job-boards.eu.greenhouse.io/*"] });
  const executablePath = process.env["CHROMIUM_PATH"];
  const context = await chromium.launchPersistentContext(join(folder, "profile"), {
    ...(executablePath ? { executablePath } : { channel: "chromium" }),
    headless: process.env["HEADED"] !== "1",
    acceptDownloads: true,
    viewport: { width: 900, height: 1000 },
    args: [
      `--disable-extensions-except=${out}`,
      `--load-extension=${out}`,
      "--enable-unsafe-extension-debugging",
      "--no-proxy-server",
      `--host-resolver-rules=MAP *:443 127.0.0.1:${PORT}, MAP * ~NOTFOUND, EXCLUDE 127.0.0.1`,
      `--ignore-certificate-errors-spki-list=${spki}`,
    ],
  });
  const worker = context.serviceWorkers()[0] ?? (await context.waitForEvent("serviceworker"));
  const browser = await context.browser()!.newBrowserCDPSession();
  return {
    context,
    browser,
    extensionId: new URL(worker.url()).host,
    seen,
    sent,
    downloads,
    close: async () => {
      await context.close();
      server.closeAllConnections();
      await new Promise((resolve) => server.close(resolve));
      rmSync(folder, { recursive: true, force: true });
    },
  };
}

type Answer = { result?: { result?: { value?: unknown }; exceptionDetails?: { text: string } }; error?: { message: string } };

/**
 * The extension's own window. Playwright does not show it, so it is driven through Chromium's
 * debugging protocol, opened by the same action as a click on the toolbar button.
 */
export class Popup {
  private next = 0;
  private waiting = new Map<number, (answer: any) => void>();

  private constructor(
    private readonly browser: CDPSession,
    private readonly session: string,
    readonly target: string,
  ) {
    browser.on("Target.receivedMessageFromTarget", ({ sessionId, message }) => {
      if (sessionId !== session) return;
      const answer = JSON.parse(message) as { id?: number };
      if (answer.id !== undefined) this.waiting.get(answer.id)?.(answer);
    });
  }

  static async open(world: World, page: Page): Promise<Popup> {
    await page.bringToFront();
    const { browser, extensionId } = world;
    const isPopup = ({ url }: { url: string }) => url.startsWith(`chrome-extension://${extensionId}/popup.html`);
    const targets = async () => (await browser.send("Target.getTargets")).targetInfos;
    for (const old of (await targets()).filter(isPopup)) {
      await browser.send("Target.closeTarget", { targetId: old.targetId });
    }
    const tabs = (await browser.send("Target.getTargets", { filter: [{ type: "tab" }] })).targetInfos;
    const tab = tabs.find(({ url }) => url === page.url());
    if (!tab) throw new Error(`No tab shows ${page.url()}`);
    await browser.send("Extensions.triggerAction" as never, { id: extensionId, targetId: tab.targetId } as never);
    for (let tries = 0; tries < 100; tries++) {
      const found = (await targets()).find(isPopup);
      if (found) {
        const { sessionId } = await browser.send("Target.attachToTarget", { targetId: found.targetId, flatten: false });
        const popup = new Popup(browser, sessionId, found.targetId);
        await popup.until("!!document.querySelector('main')");
        return popup;
      }
      await new Promise((resolve) => setTimeout(resolve, 50));
    }
    throw new Error("The popup did not open");
  }

  async send(method: string, params: object = {}): Promise<any> {
    const id = ++this.next;
    const answer = new Promise<Answer>((resolve) => this.waiting.set(id, resolve));
    await this.browser.send("Target.sendMessageToTarget", {
      sessionId: this.session,
      message: JSON.stringify({ id, method, params }),
    });
    const { result, error } = await answer;
    if (error) throw new Error(error.message);
    return result;
  }

  async run<T>(code: string): Promise<T> {
    const { result, exceptionDetails } = await this.send("Runtime.evaluate", {
      expression: code,
      awaitPromise: true,
      returnByValue: true,
    });
    if (exceptionDetails) throw new Error(`${exceptionDetails.text} in ${code}`);
    return result.value as T;
  }

  async until(code: string, ms = 15_000): Promise<void> {
    const end = Date.now() + ms;
    while (!(await this.run<boolean>(code))) {
      if (Date.now() > end) throw new Error(`Waited for ${code}. The popup says: ${await this.text()}`);
      await new Promise((resolve) => setTimeout(resolve, 50));
    }
  }

  text(): Promise<string> {
    return this.run("document.body.innerText");
  }

  async type(selector: string, value: string): Promise<void> {
    await this.run(`{ const el = document.querySelector(${JSON.stringify(selector)}); el.focus(); el.select(); }`);
    await this.send("Input.insertText", { text: value });
  }

  /** A real mouse click, because Chrome asks for permissions only after one. */
  async click(selector: string): Promise<void> {
    const name = JSON.stringify(selector);
    await this.until(`!!document.querySelector(${name}) && !document.querySelector(${name}).disabled`);
    const at = await this.run<{ x: number; y: number }>(
      `(() => { const el = document.querySelector(${name}); el.scrollIntoView({ block: "center" }); const box = el.getBoundingClientRect(); return { x: box.x + box.width / 2, y: box.y + box.height / 2 }; })()`,
    );
    for (const type of ["mousePressed", "mouseReleased"]) {
      await this.send("Input.dispatchMouseEvent", { type, ...at, button: "left", clickCount: 1 });
    }
  }

  async shot(name: string): Promise<void> {
    const folder = process.env["SHOTS"];
    if (!folder) return;
    mkdirSync(folder, { recursive: true });
    for (const theme of ["light", "dark"]) {
      await this.send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-color-scheme", value: theme }] });
      // Chrome lets the window grow to 600 px and scrolls after that. The picture shows all of it.
      const { width, height } = await this.run<{ width: number; height: number }>(
        "new Promise((done) => setTimeout(() => done({ width: document.body.scrollWidth, height: document.documentElement.scrollHeight }), 300))",
      );
      const { data } = await this.send("Page.captureScreenshot", {
        format: "png",
        captureBeyondViewport: true,
        clip: { x: 0, y: 0, width, height, scale: 1 },
      });
      writeFileSync(join(folder, `${name}-${theme}.png`), Buffer.from(data as string, "base64"));
    }
    await this.send("Emulation.setEmulatedMedia", { features: [] });
  }
}
