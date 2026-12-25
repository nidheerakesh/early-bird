/**
 * Runs the screens in a normal browser for development and tests, against the dev proxy.
 * The packaged app never uses this.
 */
import type { Application, Health, Me, OpeningPage } from "../types";
import { type Bridge, OfflineError, type OfflineCopy, type Query, toApiError } from "./index";

const store = {
  get: <T>(key: string): T | null => JSON.parse(sessionStorage.getItem(key) ?? "null"),
  set: (key: string, value: unknown) => sessionStorage.setItem(key, JSON.stringify(value)),
};

function address(path: string, query: Query = {}): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value === null || value === undefined || value === "") continue;
    for (const item of Array.isArray(value) ? value : [value]) params.append(key, String(item));
  }
  const text = params.toString();
  return `/api${path}${text ? `?${text}` : ""}`;
}

async function send(path: string, init: RequestInit, query?: Query): Promise<Response> {
  const token = store.get<string>("token");
  const headers = new Headers(init.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  let response: Response;
  try {
    response = await fetch(address(path, query), { ...init, headers });
  } catch {
    throw new OfflineError();
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    // The proxy answers 502 to 504 without a body when the server is down. With one, the
    // server itself is explaining a problem, such as an email that could not be sent.
    if ([502, 503, 504].includes(response.status) && !body?.detail) throw new OfflineError();
    throw toApiError(response.status, body);
  }
  return response;
}

async function json<T>(response: Response): Promise<T> {
  return (response.status === 204 ? undefined : await response.json()) as T;
}

async function download(path: string, name: string, query?: Query) {
  const blob = await (await send(path, {}, query)).blob();
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = name;
  link.click();
  URL.revokeObjectURL(link.href);
}

export const browserBridge: Bridge = {
  async getServer() {
    return store.get("server");
  },
  async setServer(url) {
    const health = await json<Health>(await send("/health", {}));
    const server = { url, name: health.name, allowedEmailDomain: health.allowed_email_domain };
    store.set("server", server);
    return server;
  },
  async getUser() {
    return store.get<Me>("user");
  },
  async signIn(email, password) {
    const signedIn = await this.request<{ token: string; user: Me }>("POST", "/auth/signin", {
      body: { email, password, client: "desktop", label: "Browser" },
    });
    store.set("token", signedIn.token);
    store.set("user", signedIn.user);
    return signedIn.user;
  },
  async signOut() {
    await this.request("POST", "/auth/signout").catch(() => undefined);
    for (const key of ["token", "user", "offline"]) sessionStorage.removeItem(key);
  },
  async request(method, path, options = {}) {
    const hasBody = options.body !== undefined;
    return json(
      await send(
        path,
        {
          method,
          body: hasBody ? JSON.stringify(options.body) : undefined,
          headers: hasBody ? { "Content-Type": "application/json" } : {},
        },
        options.query,
      ),
    );
  },
  async upload(path, file, fields = {}) {
    const form = new FormData();
    form.set("file", file);
    for (const [key, value] of Object.entries(fields)) form.set(key, value);
    return json(await send(path, { method: "POST", body: form }));
  },
  async saveFile(path, suggestedName, query) {
    await download(path, suggestedName, query);
    return true;
  },
  openFile: download,
  async openLink(url) {
    window.open(url, "_blank", "noopener,noreferrer");
  },
  async sync() {
    const openings = await this.request<OpeningPage>("GET", "/openings", {
      query: { show_all: true, limit: 500 },
    });
    const applications = await this.request<Application[]>("GET", "/applications");
    const copy: OfflineCopy = {
      syncedAt: new Date().toISOString(),
      openings: openings.items,
      applications,
    };
    store.set("offline", copy);
    return copy;
  },
  async readOffline() {
    return store.get("offline");
  },
  async notify(title, body) {
    console.info(`Notification: ${title}. ${body}`);
  },
  async getSetting(key) {
    return localStorage.getItem(`setting.${key}`);
  },
  async setSetting(key, value) {
    localStorage.setItem(`setting.${key}`, value);
  },
};
