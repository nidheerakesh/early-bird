/** Stands in for the server and the native side in these screens' tests. */
import type { Bridge, OfflineCopy, Query } from "@/lib/bridge";
import type { Me } from "@/lib/types";

interface Call {
  method: string;
  path: string;
  query?: Query;
  body?: unknown;
}
type Answer = (call: Call) => unknown;

const answers = new Map<string, Answer>();

export const calls: Call[] = [];
export const saved: { copy: OfflineCopy | null; user: Partial<Me> | null } = {
  copy: null,
  user: null,
};

/** Sets the answer to one request, such as `answer("GET /openings", () => page)`. */
export const answer = (request: string, reply: Answer) => void answers.set(request, reply);

export function resetBridge() {
  answers.clear();
  calls.length = 0;
  saved.copy = null;
  saved.user = { role: "student" };
  answer("GET /resumes", () => []);
  for (const mock of [fake.upload, fake.saveFile, fake.openFile, fake.openLink, fake.sync])
    mock.mockReset();
  fake.openLink.mockResolvedValue(undefined);
  fake.openFile.mockResolvedValue(undefined);
  fake.saveFile.mockResolvedValue(true);
}

export const sent = (method: string, path: string) =>
  calls.filter((call) => call.method === method && call.path === path);

export const fake = {
  request: async (
    method: string,
    path: string,
    options: { query?: Query; body?: unknown } = {},
  ) => {
    const call = { method, path, ...options };
    calls.push(call);
    const reply = answers.get(`${method} ${path}`);
    if (!reply) throw new Error(`No answer set for ${method} ${path}`);
    return reply(call);
  },
  readOffline: async () => saved.copy,
  getUser: async () => saved.user as Me | null,
  upload: vi.fn<Bridge["upload"]>(),
  saveFile: vi.fn<Bridge["saveFile"]>(),
  openFile: vi.fn<Bridge["openFile"]>(),
  openLink: vi.fn<Bridge["openLink"]>(),
  sync: vi.fn<Bridge["sync"]>(),
};
