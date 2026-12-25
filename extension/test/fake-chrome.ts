/** Just enough of Chrome for the background: storage, one tab, permissions and scripting. */
import { vi } from "vitest";

type Listener = (message: unknown, sender: object, reply: (value: unknown) => void) => boolean;

export function fakeChrome() {
  const log: string[] = [];
  const area = (name: string) => {
    let data: Record<string, unknown> = {};
    return {
      get data() {
        return data;
      },
      get: async () => structuredClone(data),
      set: async (values: object) => {
        log.push(`${name}.set`);
        data = { ...data, ...structuredClone(values) };
      },
      remove: async (keys: string[]) => {
        for (const key of keys) delete data[key];
      },
      clear: async () => {
        data = {};
      },
      setAccessLevel: async ({ accessLevel }: { accessLevel: string }) => {
        log.push(`${name}.${accessLevel}`);
      },
    };
  };
  const listeners: Listener[] = [];
  const fake = {
    log,
    listeners,
    tab: { id: 1, url: "", title: "" },
    allowed: new Set<string>(),
    storage: { local: area("local"), session: area("session") },
    permissions: {
      contains: async ({ origins }: { origins: string[] }) => origins.every((o) => fake.allowed.has(o)),
      remove: async ({ origins }: { origins: string[] }) => {
        for (const origin of origins) fake.allowed.delete(origin);
        return true;
      },
    },
    tabs: { get: async () => ({ ...fake.tab }), onRemoved: { addListener: () => {} } },
    scripting: {
      executeScript: vi.fn(async (_injection: object): Promise<{ result?: unknown }[]> => []),
      insertCSS: vi.fn(async () => {}),
      removeCSS: vi.fn(async () => {}),
    },
    runtime: {
      id: "extension-id",
      getURL: (path: string) => `chrome-extension://extension-id/${path}`,
      getPlatformInfo: async () => ({ os: "linux" }),
      onMessage: { addListener: (listener: Listener) => listeners.push(listener) },
    },
  };
  return fake;
}

export type FakeChrome = ReturnType<typeof fakeChrome>;
