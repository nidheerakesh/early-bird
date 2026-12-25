/**
 * Which pages the extension works on. This is the only list: the popup, the background and the
 * script put into the page all ask here.
 */
export type Platform = "greenhouse" | "lever" | "google-forms";

export type Site =
  | { kind: "form"; platform: Platform }
  /** A company's own page that may hold a Greenhouse form in a frame. */
  | { kind: "maybe-embedded" }
  | { kind: "off" }
  | { kind: "unsupported" };

export const GREENHOUSE_HOSTS: ReadonlySet<string> = new Set([
  "boards.greenhouse.io",
  "job-boards.greenhouse.io",
  "boards.eu.greenhouse.io",
  "job-boards.eu.greenhouse.io",
]);
export const LEVER_HOSTS: ReadonlySet<string> = new Set(["jobs.lever.co", "jobs.eu.lever.co"]);

const GOOGLE_FORM_PATH = /^\/forms\/(u\/\d+\/)?d\/(e\/)?[\w-]+\/(viewform|formResponse)\/?$/;

export const PLATFORM_NAMES: Record<Platform, string> = {
  greenhouse: "Greenhouse",
  lever: "Lever",
  "google-forms": "Google Forms",
};

export function siteOf(address: string | undefined): Site {
  let url: URL;
  try {
    url = new URL(address ?? "");
  } catch {
    return { kind: "unsupported" };
  }
  const host = url.hostname.toLowerCase().replace(/\.+$/, "");
  // First, and whatever the scheme: LinkedIn's rules do not allow tools like this one.
  if (host === "linkedin.com" || host.endsWith(".linkedin.com")) return { kind: "off" };
  if (url.protocol !== "https:") return { kind: "unsupported" };
  if (GREENHOUSE_HOSTS.has(host)) return { kind: "form", platform: "greenhouse" };
  if (LEVER_HOSTS.has(host)) return { kind: "form", platform: "lever" };
  if (host === "docs.google.com" && GOOGLE_FORM_PATH.test(url.pathname)) {
    return { kind: "form", platform: "google-forms" };
  }
  if (url.searchParams.has("gh_jid")) return { kind: "maybe-embedded" };
  return { kind: "unsupported" };
}

export function platformOf(address: string | undefined): Platform | null {
  const site = siteOf(address);
  return site.kind === "form" ? site.platform : null;
}
