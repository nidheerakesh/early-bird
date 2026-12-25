/** The packaged app's side of the bridge: each call goes to a command in src-tauri. */
import { invoke, type InvokeArgs, type InvokeOptions } from "@tauri-apps/api/core";
import { ApiError, type Bridge, OfflineError, type Query, toApiError } from "./index";

/** How the native half reports trouble. See failure.rs. */
type Failure =
  | { kind: "offline" }
  | { kind: "api"; status: number; body: unknown }
  | { kind: "local"; message: string };

/** Fired on the window when the server no longer accepts the sign-in. The detail says why. */
export const SESSION_ENDED = "session-ended";

const LARGEST_UPLOAD = 20 * 1024 * 1024;

function toError(failure: unknown): Error {
  const known = failure as Failure | null;
  switch (known?.kind) {
    case "offline":
      return new OfflineError();
    case "api":
      return toApiError(known.status, known.body);
    case "local":
      // Status 0: it went wrong on this computer, and the message can be shown as it is.
      return new ApiError(0, known.message);
    default:
      return new Error("Something went wrong in the app. Start it again.");
  }
}

async function call<T>(command: string, args?: InvokeArgs, options?: InvokeOptions): Promise<T> {
  try {
    return await invoke<T>(command, args, options);
  } catch (failure) {
    const error = toError(failure);
    if (error instanceof ApiError && error.status === 401 && command !== "sign_in") {
      window.dispatchEvent(new CustomEvent(SESSION_ENDED, { detail: error }));
    }
    throw error;
  }
}

/** Lists become repeated names, and empty values are left out, as in the browser bridge. */
function pairs(query: Query = {}): [string, string][] {
  return Object.entries(query).flatMap(([name, value]) => {
    if (value === null || value === undefined || value === "") return [];
    return (Array.isArray(value) ? value : [value]).map((item): [string, string] => [
      name,
      String(item),
    ]);
  });
}

export const tauriBridge: Bridge = {
  getServer: () => call("get_server"),
  setServer: (url) => call("set_server", { url }),

  getUser: () => call("get_user"),
  signIn: (email, password) => call("sign_in", { email, password }),
  signOut: () => call("sign_out"),

  request: (method, path, options = {}) =>
    call("request", {
      method,
      path,
      query: pairs(options.query),
      body: options.body ?? null,
    }),
  async upload(path, file, fields = {}) {
    if (file.size > LARGEST_UPLOAD) {
      throw new ApiError(0, "This file is too large. Choose one under 20 MB.");
    }
    const about = { path, name: file.name, kind: file.type, fields };
    return call("upload", new Uint8Array(await file.arrayBuffer()), {
      headers: { "x-upload": encodeURIComponent(JSON.stringify(about)) },
    });
  },
  saveFile: (path, suggestedName, query) =>
    call("save_file", { path, name: suggestedName, query: pairs(query) }),
  openFile: (path, name, query) => call("open_file", { path, name, query: pairs(query) }),
  openLink: (url) => call("open_link", { url }),

  sync: () => call("sync"),
  readOffline: () => call("read_offline"),

  notify: (title, body) => call("notify", { title, body }),
  getSetting: (key) => call("get_setting", { key }),
  setSetting: (key, value) => call("set_setting", { key, value }),
};
