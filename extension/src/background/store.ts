/**
 * What the extension remembers. The sign-in token is in storage.local so that it survives a
 * restart of Chrome. Everything about a form lives in storage.session, which is only in memory.
 * Both are closed to scripts in pages before anything is written.
 */
import type { FillResult, Pending } from "../shared/types";

interface Kept {
  server: string;
  emailHint: string;
  token: string;
  email: string;
}

interface Passing {
  draftServer: string;
  notice: string;
  pending: Pending[];
  results: Record<string, { url: string; result: FillResult }>;
}

let locked: Promise<unknown> | null = null;

/** Must be called when the background starts, and is awaited before every read and write. */
export function lockStorage(): Promise<unknown> {
  locked ??= Promise.all([
    chrome.storage.local.setAccessLevel({ accessLevel: "TRUSTED_CONTEXTS" }),
    chrome.storage.session.setAccessLevel({ accessLevel: "TRUSTED_CONTEXTS" }),
  ]);
  return locked;
}

async function read<T extends object>(area: chrome.storage.StorageArea): Promise<Partial<T>> {
  await lockStorage();
  return (await area.get(null)) as Partial<T>;
}

export const readKept = () => read<Kept>(chrome.storage.local);
export const readPassing = () => read<Passing>(chrome.storage.session);

export async function keep(values: Partial<Kept>): Promise<void> {
  await lockStorage();
  await chrome.storage.local.set(values);
}

export async function pass(values: Partial<Passing>): Promise<void> {
  await lockStorage();
  await chrome.storage.session.set(values);
}

/** Signed out: the token goes, and so does everything about forms. The server address stays. */
export async function forgetUser(notice = ""): Promise<void> {
  await lockStorage();
  await chrome.storage.local.remove(["token", "email"]);
  await chrome.storage.session.clear();
  if (notice) await chrome.storage.session.set({ notice });
}

export async function forgetEverything(): Promise<void> {
  await lockStorage();
  await chrome.storage.local.clear();
  await chrome.storage.session.clear();
}
