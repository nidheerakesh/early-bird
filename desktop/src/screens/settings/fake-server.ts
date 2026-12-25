/**
 * A made-up server behind the bridge, for tests. It imports no screens, because the mocked bridge
 * module loads this file and the screens load that module.
 */
import { vi } from "vitest";
import type { Bridge } from "@/lib/bridge";
import type { Me } from "@/lib/types";

type Answer = (body: unknown) => unknown;

/** Answers by "METHOD /path". A missing one fails the test's request with a clear message. */
export const answers = new Map<string, Answer>();
export const calls: { method: string; path: string; body?: unknown }[] = [];
export const settings = new Map<string, string>();

export const student: Me = {
  id: "u1",
  email: "asha@college.example",
  personal_email: null,
  role: "student",
  digest_enabled: false,
  consent_version: "1",
  created_at: "2026-12-01T05:00:00Z",
};

export const fakeBridge = {
  getServer: vi.fn(async () => ({
    url: "https://openings.example",
    name: "Openings",
    allowedEmailDomain: "college.example",
  })),
  signOut: vi.fn(async () => undefined),
  request: vi.fn(async (method: string, path: string, options?: { body?: unknown }) => {
    calls.push({ method, path, body: options?.body });
    const answer = answers.get(`${method} ${path}`);
    if (!answer) throw new Error(`No answer for ${method} ${path}`);
    return answer(options?.body);
  }),
  upload: vi.fn(async () => ({})),
  saveFile: vi.fn(async () => true),
  openLink: vi.fn(async () => undefined),
  readOffline: vi.fn(async () => null),
  sync: vi.fn(async () => ({ syncedAt: "", openings: [], applications: [] })),
  getSetting: vi.fn(async (key: string) => settings.get(key) ?? null),
  setSetting: vi.fn(async (key: string, value: string) => {
    settings.set(key, value);
  }),
} satisfies Partial<Record<keyof Bridge, unknown>>;

export function resetServer() {
  answers.clear();
  calls.length = 0;
  settings.clear();
  vi.clearAllMocks();
  answers.set("GET /me", () => student);
}

export const sent = (method: string, path: string) =>
  calls.filter((call) => call.method === method && call.path === path).map((call) => call.body);
