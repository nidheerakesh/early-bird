/** A made-up bridge for the tests in this folder. Imports only types, as it is part of a mock. */
import type { Bridge, OfflineCopy, Server } from "@/lib/bridge";
import type { Application, Me } from "@/lib/types";

export const SERVER: Server = {
  url: "https://tracker.example",
  name: "Tracker",
  allowedEmailDomain: "college.example",
};

export const ASHA: Me = {
  id: "00000000-0000-4000-8000-000000000001",
  email: "asha@college.example",
  personal_email: null,
  role: "student",
  digest_enabled: false,
  consent_version: "1",
  created_at: "2026-12-01T00:00:00Z",
};

export function application(changes: Partial<Application> = {}): Application {
  return {
    id: "a1",
    opening_id: null,
    kind: "job",
    organisation: "Example Labs",
    role: "Data intern",
    link: "https://jobs.example/1",
    status: "saved",
    applied_on: null,
    resume_id: null,
    resume_label: null,
    deadline: "2027-01-10",
    notes: "",
    last_activity_at: "2026-12-20T00:00:00Z",
    created_at: "2026-12-20T00:00:00Z",
    updated_at: "2026-12-20T00:00:00Z",
    ...changes,
  };
}

export const COPY: OfflineCopy = {
  syncedAt: "2026-12-25T01:35:00Z",
  openings: [],
  applications: [],
};

type Answer = (body: unknown) => unknown;

/** Answers by "METHOD /path". Tests put functions here that return or throw. */
export const answers: Record<string, Answer> = {};
export const settings = new Map<string, string>();

function methods(): Bridge {
  return {
    getServer: async () => SERVER,
    setServer: async () => SERVER,
    getUser: async () => ASHA,
    signIn: async () => ASHA,
    signOut: async () => undefined,
    request: async (method, path, options) => {
      const answer = answers[`${method} ${path}`];
      if (!answer) throw new Error(`No answer for ${method} ${path}`);
      return answer(options?.body) as never;
    },
    upload: async () => undefined as never,
    saveFile: async () => true,
    openFile: async () => undefined,
    openLink: async () => undefined,
    sync: async () => COPY,
    readOffline: async () => COPY,
    notify: async () => undefined,
    getSetting: async (key) => settings.get(key) ?? null,
    setSetting: async (key, value) => void settings.set(key, value),
  };
}

export const fake = {} as { [Name in keyof Bridge]: ReturnType<typeof vi.fn<Bridge[Name]>> };

/** Call before each test: someone is signed in and everything works. */
export function resetFake(): void {
  for (const [name, method] of Object.entries(methods())) {
    Object.assign(fake, { [name]: vi.fn(method) });
  }
  settings.clear();
  for (const name of Object.keys(answers)) delete answers[name];
  answers["GET /me"] = () => ASHA;
}
