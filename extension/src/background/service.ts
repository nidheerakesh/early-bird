/** What the popup can ask for. */
import { recordAddress } from "../shared/canonical";
import { originPattern, parseServerAddress } from "../shared/server-address";
import { clean } from "../shared/text";
import type {
  FieldResult,
  FillResult,
  Pending,
  RequestName,
  Requests,
  Resume,
  ResumeOutcome,
  State,
} from "../shared/types";
import * as api from "./api";
import { Problem } from "./api";
import { isResumeQuestion, planForm } from "./matcher";
import * as page from "./page";
import {
  forgetEverything,
  forgetUser,
  keep,
  pass,
  readKept,
  readPassing,
} from "./store";

type Handlers = {
  [Name in RequestName]: (input: Requests[Name]["in"]) => Promise<Requests[Name]["out"]>;
};

const busy = new Set<number>();

async function state({ tabId }: { tabId: number }): Promise<State> {
  const [kept, passing, tab] = await Promise.all([readKept(), readPassing(), page.viewTab(tabId)]);
  const pending = passing.pending ?? [];
  const address = "url" in tab ? tab.url : null;
  const last = passing.results?.[tabId];
  return {
    server: kept.server ?? null,
    draftServer: passing.draftServer ?? "",
    emailHint: kept.emailHint ?? "",
    email: kept.token ? (kept.email ?? "") : null,
    notice: passing.notice ?? "",
    tab,
    result: last && last.url === address ? last.result : null,
    pending:
      pending.find((item) => item.url === address) ??
      pending.find((item) => item.tabId === tabId) ??
      pending[0] ??
      null,
  };
}

async function setServer({ address }: { address: string }): Promise<null> {
  const parsed = parseServerAddress(address, __ALLOW_LOCAL_SERVER__);
  if (!parsed.ok) throw new Problem(parsed.message);
  const { origin } = parsed;
  if (!(await chrome.permissions.contains({ origins: [originPattern(origin)] }))) {
    throw new Problem("Chrome needs your permission before the extension can use this server.");
  }
  const { emailDomain } = await api.checkServer(origin);
  const before = (await readKept()).server;
  await forgetEverything();
  await keep({ server: origin, emailHint: emailDomain ? `you@${emailDomain}` : "" });
  if (before && before !== origin) await dropPermission(before);
  return null;
}

async function dropPermission(origin: string): Promise<void> {
  try {
    await chrome.permissions.remove({ origins: [originPattern(origin)] });
  } catch {
    // Nothing depends on it: the extension only ever talks to the saved address.
  }
}

async function endSession(): Promise<void> {
  try {
    await api.signOut();
  } catch {
    // Offline or already ended. The token is forgotten here either way.
  }
  await forgetUser();
}

async function signIn({ email, password }: { email: string; password: string }): Promise<null> {
  const { server } = await readKept();
  if (!server) throw new Problem("Enter your server's address first.");
  const { os } = await chrome.runtime.getPlatformInfo();
  const names: Record<string, string> = { linux: "Linux", mac: "Mac", win: "Windows", cros: "ChromeOS" };
  const signedIn = await api.signIn(server, email.trim(), password, `Chrome on ${names[os] ?? os}`);
  await keep(signedIn);
  await pass({ notice: "" });
  return null;
}

async function fileFor(resumeId: string): Promise<{ resume: Resume; base64: string; type: string }> {
  const resume = (await api.getResumes()).find(({ id }) => id === resumeId);
  if (!resume) throw new Problem("This resume is no longer on the server. Choose another one.");
  return { resume, ...(await api.getResumeFile(resume)) };
}

async function fill({ tabId, resumeId }: Requests["fill"]["in"]): Promise<FillResult> {
  if (busy.has(tabId)) throw new Problem("This form is already being filled.");
  busy.add(tabId);
  try {
    return await fillForm(tabId, resumeId);
  } finally {
    busy.delete(tabId);
  }
}

async function fillForm(tabId: number, resumeId: string | null): Promise<FillResult> {
  const { email, token } = await readKept();
  if (!token) throw new Problem("Sign in to continue.", true);
  const targets = await page.openForm(tabId);
  const scans = [];
  for (const target of targets) {
    const scan = await page.scan(target);
    if (scan && scan.fields.length > 0) scans.push({ target, scan });
  }
  if (scans.length === 0) {
    throw new Problem("No application form was found here. Open the form itself, then try again.");
  }

  const profile = await api.getProfile();
  const chosen = resumeId ? await fileFor(resumeId) : null;
  const fields: FieldResult[] = [];
  let resume: ResumeOutcome = chosen ? "no-field" : "none-chosen";
  for (const { target, scan } of scans) {
    const question = scan.fields.find(isResumeQuestion);
    const steps = planForm(scan, profile, email ?? "");
    const step = steps.find(({ key }) => key === question?.key);
    let file = null;
    if (scan.attached) resume = "already-there";
    if (question && step) {
      if (question.state === "theirs") resume = "already-there";
      else if (!chosen) step.note = "No resume was chosen.";
      else if (question.kind === "file-button") {
        resume = "by-hand";
        step.status = "look";
        step.note = "This page takes files only from you. Attach your resume by hand.";
      } else {
        file = {
          key: question.key,
          filename: chosen.resume.filename,
          contentType: chosen.type,
          base64: chosen.base64,
        };
      }
    }
    const results = await page.apply(target, steps, file);
    if (file) {
      const outcome = results.find(({ key }) => key === file.key);
      resume = outcome?.status === "filled" ? "attached" : "by-hand";
    }
    fields.push(...results.map((item) => ({ ...item, label: clean(item.label, 160) })));
  }

  const result: FillResult = { fields, resume, resumeId };
  await remember(tabId, result, scans[0]!.scan);
  return result;
}

async function remember(
  tabId: number,
  result: FillResult,
  heading: { organisation: string; role: string },
): Promise<void> {
  const tab = await page.viewTab(tabId);
  if (!("url" in tab)) return;
  const { pending = [], results = {} } = await readPassing();
  // An application can have several pages, and only one of them takes the resume.
  const used =
    result.resume === "attached" || result.resume === "by-hand"
      ? result.resumeId
      : (pending.find(({ url }) => url === tab.url)?.resumeId ?? null);
  const item: Pending = {
    tabId,
    url: tab.url,
    organisation: heading.organisation || tab.organisation,
    role: heading.role || tab.role,
    resumeId: used,
  };
  await pass({
    results: { ...results, [tabId]: { url: tab.url, result } },
    pending: [item, ...pending.filter(({ url }) => url !== tab.url)].slice(0, 10),
  });
}

async function dismiss({ url }: { url: string }): Promise<null> {
  const { pending = [] } = await readPassing();
  await pass({ pending: pending.filter((item) => item.url !== url) });
  return null;
}

async function record(input: Requests["record"]["in"]): Promise<null> {
  const organisation = clean(input.organisation, 200);
  const role = clean(input.role, 200);
  if (!organisation || !role) throw new Problem("Enter the organisation and the role.");
  const url = recordAddress(input.url);
  await api.recordSubmission({ url, organisation, role, resume_id: input.resumeId });
  return dismiss({ url });
}

export const handlers: Handlers = {
  state,
  setServer,
  signIn,
  fill,
  record,
  dismiss,
  draftServer: async ({ address }) => {
    await pass({ draftServer: clean(address, 300) });
    return null;
  },
  forgetServer: async () => {
    const { server, token } = await readKept();
    if (token) await endSession();
    await forgetEverything();
    if (server) await dropPermission(server);
    return null;
  },
  signOut: async () => {
    await endSession();
    return null;
  },
  resumes: () => api.getResumes(),
  resumeFile: async ({ resumeId }) => {
    const { resume, base64 } = await fileFor(resumeId);
    return { filename: resume.filename, base64 };
  },
  clear: async ({ tabId }) => {
    await page.clear(tabId);
    return null;
  },
};

/** Called when a tab closes: what was filled there can no longer be shown. */
export async function forgetTab(tabId: number): Promise<void> {
  const { results = {} } = await readPassing();
  if (!(tabId in results)) return;
  delete results[tabId];
  await pass({ results });
}
