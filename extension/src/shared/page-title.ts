import type { Platform } from "./sites";
import { clean } from "./text";

/** Organisation and role from a page's title, as a first guess the user can correct. */
export function fromTitle(
  platform: Platform,
  title: string | undefined,
): { organisation: string; role: string } {
  const text = clean(title, 200);
  if (platform === "greenhouse") {
    const match = /^job application for (.+) at (.+)$/i.exec(text);
    return match ? { role: match[1]!, organisation: match[2]! } : { role: "", organisation: "" };
  }
  if (platform === "lever") {
    // "Organisation - Role". A role can have dashes of its own, so split at the first one.
    const at = text.indexOf(" - ");
    return at > 0
      ? { organisation: text.slice(0, at), role: text.slice(at + 3) }
      : { role: "", organisation: "" };
  }
  // A Google Form's title is whatever its owner wrote. It often names the role.
  return { role: text.replace(/\s+[-–]\s+google forms$/i, ""), organisation: "" };
}
