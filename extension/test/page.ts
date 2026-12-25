/** Opens one of the made-up forms in jsdom and fills it, with no browser and no server. */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { build } from "esbuild";
import { JSDOM } from "jsdom";
import { planForm } from "../src/background/matcher";
import type { PageSession as Session } from "../src/content/session";
import type { FieldResult, Profile, Scan } from "../src/shared/types";
import { EMAIL, PROFILE } from "./people";

export const FORMS = join(import.meta.dirname, "forms");

export const ADDRESSES = {
  greenhouse: "https://job-boards.greenhouse.io/ternlabs/jobs/4000001",
  "greenhouse-classic": "https://boards.greenhouse.io/heron/jobs/4000002",
  lever: "https://jobs.lever.co/osprey/0a0a0a0a-0000-4000-8000-000000000001/apply",
  "google-form": "https://docs.google.com/forms/d/e/1FAIpQLSexample/viewform",
} as const;

export type FormName = keyof typeof ADDRESSES;

export async function reactForm(): Promise<string> {
  const result = await build({
    entryPoints: [join(FORMS, "greenhouse-app.jsx")],
    bundle: true,
    write: false,
    jsx: "automatic",
    format: "iife",
    define: { "process.env.NODE_ENV": '"production"' },
    logLevel: "error",
  });
  return result.outputFiles[0]!.text;
}

async function contentScript(): Promise<string> {
  const result = await build({
    entryPoints: [join(import.meta.dirname, "../src/content/index.ts")],
    bundle: true,
    write: false,
    format: "iife",
  });
  return result.outputFiles[0]!.text;
}

export interface Page {
  window: JSDOM["window"] & Record<string, any>;
  document: Document;
  session: Session;
  submits: () => number;
  get: <E extends HTMLElement = HTMLInputElement>(selector: string) => E;
  fill: (profile?: Profile) => Promise<{ scan: Scan; results: FieldResult[] }>;
  result: (label: string | RegExp) => FieldResult;
}

/** The real content script runs inside the page, as Chrome would run it. */
export async function openPage(
  name: FormName,
  options: { address?: string; html?: string } = {},
): Promise<Page> {
  const html = options.html ?? readFileSync(join(FORMS, `${name}.html`), "utf8");
  const dom = new JSDOM(html.replace(/<script src=.*?<\/script>/g, ""), {
    url: options.address ?? ADDRESSES[name],
    runScripts: "outside-only",
    pretendToBeVisual: true,
  });
  const window = dom.window as Page["window"];
  let submits = 0;
  window.document.addEventListener("submit", (event: Event) => {
    submits++;
    event.preventDefault();
  });
  // Pressing a button or a link, or a key, would be a step towards sending as well.
  const tries = { capture: true };
  window.document.addEventListener("keydown", () => submits++, tries);
  window.document.addEventListener("keypress", () => submits++, tries);
  window.document.addEventListener(
    "click",
    ({ target }: Event) => {
      if ((target as Element).closest("button, a, [role=button], [type=submit]")) submits++;
    },
    tries,
  );
  if (!options.html) {
    if (name === "greenhouse") window.eval(await reactForm());
    else if (name !== "greenhouse-classic") {
      window.eval(readFileSync(join(FORMS, `${name}.js`), "utf8"));
    }
  }
  window.eval(await contentScript());
  const session = window["formHelp"] as Session;
  let last: FieldResult[] = [];
  return {
    window,
    document: window.document,
    session,
    submits: () => submits + Number(window["submits"] ?? 0),
    get: (selector) => {
      const el = window.document.querySelector(selector);
      if (!el) throw new Error(`Nothing matches ${selector}`);
      return el as never;
    },
    fill: async (profile = PROFILE) => {
      const scan = session.scan()!;
      last = await session.apply(planForm(scan, profile, EMAIL), null);
      return { scan, results: last };
    },
    result: (label) => {
      const found = last.filter((item) =>
        typeof label === "string" ? item.label === label : label.test(item.label),
      );
      if (found.length !== 1) {
        throw new Error(`${found.length} results for ${label} in ${last.map((r) => r.label).join("; ")}`);
      }
      return found[0]!;
    },
  };
}
