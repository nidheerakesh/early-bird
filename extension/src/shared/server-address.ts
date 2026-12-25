export type AddressResult = { ok: true; origin: string } | { ok: false; message: string };

const LOCAL_HOSTS = new Set(["localhost", "127.0.0.1"]);

/** Turns what someone typed into the one origin the extension will ever talk to. */
export function parseServerAddress(typed: string, allowLocal: boolean): AddressResult {
  const text = typed.trim();
  if (!text) return { ok: false, message: "Enter your server's address." };
  let url: URL;
  try {
    url = new URL(/^[a-z][a-z\d+.-]*:\/\//i.test(text) ? text : `https://${text}`);
  } catch {
    return { ok: false, message: "This is not a web address. Example: https://openings.example" };
  }
  if (url.username || url.password) {
    return { ok: false, message: "Leave names and passwords out of the address." };
  }
  if (url.protocol === "https:") return { ok: true, origin: url.origin };
  if (url.protocol === "http:" && allowLocal && LOCAL_HOSTS.has(url.hostname)) {
    return { ok: true, origin: url.origin };
  }
  return { ok: false, message: "The address must start with https://" };
}

/** Chrome's name for permission to one origin. Match patterns have no port. */
export function originPattern(origin: string): string {
  const url = new URL(origin);
  return `${url.protocol}//${url.hostname}/*`;
}
