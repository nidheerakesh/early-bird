/** Talks to the user's own server, and to nothing else. */
import type { Profile, Resume } from "../shared/types";
import { clean } from "../shared/text";
import { forgetUser, readKept } from "./store";

/** A problem that can be shown to the user as it is. */
export class Problem extends Error {
  constructor(
    message: string,
    readonly signedOut = false,
  ) {
    super(message);
  }
}

const MAX_RESUME_BYTES = 20 * 1024 * 1024;

async function send(origin: string, path: string, init: RequestInit): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(new URL(path, origin), {
      ...init,
      // A redirect could carry the token or the password to another server.
      redirect: "error",
      credentials: "omit",
      cache: "no-store",
      referrerPolicy: "no-referrer",
      signal: AbortSignal.timeout(20_000),
    });
  } catch {
    throw new Problem("The server cannot be reached. Check your connection and try again.");
  }
  if (response.ok) return response;
  let detail: unknown;
  try {
    detail = ((await response.json()) as { detail?: unknown }).detail;
  } catch {
    detail = null;
  }
  const said = typeof detail === "string" ? clean(detail, 300) : "";
  if (response.status >= 500) throw new Problem("The server had a problem. Try again in a while.");
  if (response.status === 422) throw new Problem(said || "Check what you entered and try again.");
  throw new StatusProblem(response.status, said || "The server did not accept this.");
}

class StatusProblem extends Problem {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

async function json(response: Response): Promise<unknown> {
  try {
    return await response.json();
  } catch {
    throw new Problem("The server sent an answer that could not be read.");
  }
}

async function asUser(path: string, init: RequestInit = {}): Promise<Response> {
  const { server, token } = await readKept();
  if (!server || !token) throw new Problem("Sign in to continue.", true);
  try {
    return await send(server, path, {
      ...init,
      headers: { ...init.headers, Authorization: `Bearer ${token}` },
    });
  } catch (error) {
    if (error instanceof StatusProblem && error.status === 401) {
      const notice = "Your sign-in has ended. Sign in again.";
      await forgetUser(notice);
      throw new Problem(notice, true);
    }
    throw error;
  }
}

const post = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

/** Is this the right kind of server? Returns the email domain it accepts. */
export async function checkServer(origin: string): Promise<{ emailDomain: string }> {
  const wrong = new Problem("There is no server for this app at that address.");
  let health: unknown;
  try {
    health = await json(await send(origin, "/api/health", {}));
  } catch (error) {
    throw error instanceof StatusProblem ? wrong : error;
  }
  const { version, allowed_email_domain: domain } = (health ?? {}) as Record<string, unknown>;
  if (typeof version !== "string" || typeof domain !== "string") throw wrong;
  return { emailDomain: clean(domain, 100) };
}

export async function signIn(
  origin: string,
  email: string,
  password: string,
  label: string,
): Promise<{ token: string; email: string }> {
  const answer = (await json(
    await send(origin, "/api/auth/signin", post({ email, password, client: "extension", label })),
  )) as { token?: unknown; user?: { email?: unknown } };
  if (typeof answer.token !== "string" || typeof answer.user?.email !== "string") {
    throw new Problem("The server sent an answer that could not be read.");
  }
  return { token: answer.token, email: answer.user.email };
}

export async function signOut(): Promise<void> {
  await asUser("/api/auth/signout", { method: "POST" });
}

export async function getProfile(): Promise<Profile> {
  return (await json(await asUser("/api/profile"))) as Profile;
}

export async function getResumes(): Promise<Resume[]> {
  return (await json(await asUser("/api/resumes"))) as Resume[];
}

export async function getResumeFile(resume: Resume): Promise<{ base64: string; type: string }> {
  const response = await asUser(`/api/resumes/${encodeURIComponent(resume.id)}/file`);
  const bytes = new Uint8Array(await response.arrayBuffer());
  if (bytes.length === 0 || bytes.length > MAX_RESUME_BYTES) {
    throw new Problem("The resume could not be read from the server.");
  }
  let binary = "";
  for (let i = 0; i < bytes.length; i += 0x8000) {
    binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  }
  return { base64: btoa(binary), type: resume.content_type };
}

export async function recordSubmission(body: {
  url: string;
  organisation: string;
  role: string;
  resume_id: string | null;
}): Promise<void> {
  await asUser("/api/applications/record-submission", post(body));
}
