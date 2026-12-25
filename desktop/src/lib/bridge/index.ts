/**
 * Everything the screens need from outside the web view. The sign-in token never reaches this
 * side: the native half keeps it in the system keyring and adds it to requests.
 */
import type { Application, Me, Opening } from "../types";
import { browserBridge } from "./browser";
import { tauriBridge } from "./tauri";

export interface Server {
  url: string;
  name: string;
  allowedEmailDomain: string;
}

export interface OfflineCopy {
  /** ISO time of the last successful sync. */
  syncedAt: string;
  openings: Opening[];
  applications: Application[];
}

export type Query = Record<string, string | number | boolean | string[] | null | undefined>;

export interface Bridge {
  /** The saved server, or null on first launch. */
  getServer(): Promise<Server | null>;
  /** Checks the address answers over HTTPS, then saves it. */
  setServer(url: string): Promise<Server>;

  /** The signed-in user as last known. Works offline. */
  getUser(): Promise<Me | null>;
  signIn(email: string, password: string): Promise<Me>;
  /** Ends the session on the server if it can be reached, and deletes the offline copy. */
  signOut(): Promise<void>;

  /** Calls the API. `path` starts after /api, such as "/openings". */
  request<T>(
    method: "GET" | "POST" | "PUT" | "PATCH" | "DELETE",
    path: string,
    options?: { query?: Query; body?: unknown },
  ): Promise<T>;
  /** Sends one file as multipart form data under the field name "file". */
  upload<T>(path: string, file: File, fields?: Record<string, string>): Promise<T>;
  /** Downloads to a place the user picks. False when they cancel. */
  saveFile(path: string, suggestedName: string, query?: Query): Promise<boolean>;
  /** Downloads to a temporary file and opens it in its usual app. */
  openFile(path: string, name: string, query?: Query): Promise<void>;
  /** Opens an https or http link in the user's own browser. */
  openLink(url: string): Promise<void>;

  /** Downloads openings and applications into the offline copy, and returns it. */
  sync(): Promise<OfflineCopy>;
  readOffline(): Promise<OfflineCopy | null>;

  /** Shows a desktop notification. */
  notify(title: string, body: string): Promise<void>;
  /** Small per-device settings, such as the theme. Kept out of the account. */
  getSetting(key: string): Promise<string | null>;
  setSetting(key: string, value: string): Promise<void>;
}

/** The server answered with an error. `message` can be shown as it is. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
    /** Messages per form field, from a 422 answer. */
    readonly fields: Record<string, string> = {},
  ) {
    super(message);
    this.name = "ApiError";
  }
}

/** The server could not be reached. */
export class OfflineError extends Error {
  constructor() {
    super("The server can't be reached. Check your connection.");
    this.name = "OfflineError";
  }
}

/** Turns an error answer's body into an ApiError. Shared by both bridges. */
export function toApiError(status: number, body: unknown): ApiError {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return new ApiError(status, detail);
  if (Array.isArray(detail)) {
    const fields: Record<string, string> = {};
    for (const item of detail as { loc?: (string | number)[]; msg?: string }[]) {
      const field = (item.loc ?? []).slice(1).join(".");
      fields[field] = (item.msg ?? "Check this field").replace(/^Value error, /, "");
    }
    return new ApiError(status, Object.values(fields)[0] ?? "Check the form", fields);
  }
  return new ApiError(status, "Something went wrong on the server.");
}

export const isTauri = "__TAURI_INTERNALS__" in globalThis;
export const bridge: Bridge = isTauri ? tauriBridge : browserBridge;
