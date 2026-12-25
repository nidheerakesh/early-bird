/** Everything that reaches into a tab goes through here, after a check of what the tab shows. */
import type { PageSession } from "../content/session";
import { isAfterSending, recordAddress } from "../shared/canonical";
import { fromTitle } from "../shared/page-title";
import { platformOf, siteOf } from "../shared/sites";
import type { FieldResult, FilePayload, Scan, Step, TabView } from "../shared/types";
import { Problem } from "./api";

declare global {
  var formHelp: PageSession | undefined;
}

export interface Target {
  tabId: number;
  /** Pins the exact page. If the tab has moved on, Chrome refuses instead of using the new one. */
  documentId: string;
}

async function urlOf(tabId: number): Promise<{ url: string; title: string }> {
  const tab = await chrome.tabs.get(tabId);
  return { url: tab.url ?? "", title: tab.title ?? "" };
}

/** Runs in the page. Only addresses of frames are read. */
function frameAddresses(): string[] {
  return [...document.querySelectorAll("iframe")].map((frame) => frame.src).slice(0, 50);
}

export async function viewTab(tabId: number): Promise<TabView> {
  const { url, title } = await urlOf(tabId);
  const site = siteOf(url);
  if (site.kind === "off" || site.kind === "unsupported") return { kind: site.kind };
  if (site.kind === "form") {
    const { platform } = site;
    return {
      kind: "form",
      platform,
      url: recordAddress(url),
      sent: isAfterSending(url),
      ...fromTitle(platform, title),
    };
  }
  try {
    const [top] = await chrome.scripting.executeScript({
      target: { tabId, frameIds: [0] },
      func: frameAddresses,
    });
    const frames = (top?.result ?? [])
      .filter((address) => platformOf(address) === "greenhouse")
      .map((address) => new URL(address).origin);
    if (frames.length === 0) return { kind: "unsupported" };
    return {
      kind: "embedded",
      platform: "greenhouse",
      url: recordAddress(url),
      frames: [...new Set(frames)],
      ...fromTitle("greenhouse", title),
    };
  } catch {
    return { kind: "unsupported" };
  }
}

/** Puts the script into the frames that hold a supported form, and into no others. */
export async function openForm(tabId: number): Promise<Target[]> {
  const site = siteOf((await urlOf(tabId)).url);
  if (site.kind !== "form" && site.kind !== "maybe-embedded") return [];
  // Without `allFrames` this is the top page only. With it, Chrome leaves out every frame that
  // the user has not allowed.
  const embedded = site.kind === "maybe-embedded";
  const seen = await chrome.scripting.executeScript({
    target: embedded ? { tabId, allFrames: true } : { tabId, frameIds: [0] },
    func: () => location.href,
  });
  const documentIds = seen
    .filter(({ result }) => platformOf(result) !== null)
    .map(({ documentId }) => documentId);
  if (documentIds.length === 0) return [];
  const target = { tabId, documentIds };
  // Taken out first, so that clicking Fill again does not pile up copies.
  await chrome.scripting.removeCSS({ target, files: ["content.css"] });
  await chrome.scripting.insertCSS({ target, files: ["content.css"] });
  await chrome.scripting.executeScript({ target, files: ["content.js"] });
  return documentIds.map((documentId) => ({ tabId, documentId }));
}

async function call<Args extends unknown[], Result>(
  { tabId, documentId }: Target,
  func: (...args: Args) => Result,
  ...args: Args
): Promise<Awaited<Result>> {
  try {
    const [frame] = await chrome.scripting.executeScript({
      target: { tabId, documentIds: [documentId] },
      func,
      args,
    });
    return frame?.result as Awaited<Result>;
  } catch {
    throw new Problem("The page changed while it was being filled. Try again.");
  }
}

export async function scan(target: Target): Promise<Scan | null> {
  return (await call(target, () => globalThis.formHelp?.scan() ?? null)) ?? null;
}

export async function apply(
  target: Target,
  steps: Step[],
  file: FilePayload | null,
): Promise<FieldResult[]> {
  const run = (given: Step[], payload: FilePayload | null) =>
    globalThis.formHelp?.apply(given, payload) ?? [];
  return (await call(target, run, steps, file)) ?? [];
}

export async function clear(tabId: number): Promise<void> {
  for (const target of await openForm(tabId)) {
    await call(target, () => globalThis.formHelp?.clear());
  }
}
