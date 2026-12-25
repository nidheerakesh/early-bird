import { siteOf } from "./sites";

/**
 * The address to record: the posting itself, without the parts that only describe this visit.
 * A Google Forms link can even carry prefilled answers, which nobody needs to keep.
 */
export function recordAddress(address: string): string {
  const url = new URL(address);
  url.hash = "";
  const site = siteOf(address);
  if (site.kind !== "form") {
    for (const name of [...url.searchParams.keys()]) {
      if (/^(utm_.*|gh_src|gclid|fbclid)$/.test(name)) url.searchParams.delete(name);
    }
    return url.href;
  }
  if (site.platform === "google-forms") {
    url.pathname = url.pathname
      .replace(/^\/forms\/u\/\d+\//, "/forms/")
      .replace(/\/formResponse\/?$/, "/viewform");
    url.search = "";
  } else if (site.platform === "lever") {
    url.pathname = url.pathname.replace(/\/(apply|thanks)\/?$/, "");
    url.search = "";
  } else {
    url.pathname = url.pathname.replace(/\/confirmation\/?$/, "");
    const kept = new URLSearchParams();
    for (const name of ["for", "token", "gh_jid"]) {
      const value = url.searchParams.get(name);
      if (value) kept.set(name, value);
    }
    url.search = kept.toString();
  }
  return url.href;
}

/**
 * Is this the page people see after sending? On Google Forms the same address is also used for a
 * form's later pages, so nothing can be told from it there.
 */
export function isAfterSending(address: string): boolean {
  const site = siteOf(address);
  if (site.kind !== "form" || site.platform === "google-forms") return false;
  return /\/(confirmation|thanks)\/?$/.test(new URL(address).pathname);
}
