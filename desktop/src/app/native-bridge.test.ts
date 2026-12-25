import type { InvokeArgs, InvokeOptions } from "@tauri-apps/api/core";
import { ApiError, OfflineError } from "@/lib/bridge";
import { SESSION_ENDED, tauriBridge } from "@/lib/bridge/tauri";

const invoke = vi.hoisted(() =>
  vi.fn(async (_command: string, _args?: InvokeArgs, _options?: InvokeOptions) => {}),
);
vi.mock("@tauri-apps/api/core", () => ({ invoke }));

beforeEach(() => invoke.mockReset());

test("queries become pairs, with lists repeated and empty values left out", async () => {
  await tauriBridge.request("GET", "/openings", {
    query: { type: ["job", "internship"], q: "", offset: 0, show_all: true, sort: null },
  });
  expect(invoke.mock.calls[0].slice(0, 2)).toEqual([
    "request",
    {
      method: "GET",
      path: "/openings",
      query: [
        ["type", "job"],
        ["type", "internship"],
        ["offset", "0"],
        ["show_all", "true"],
      ],
      body: null,
    },
  ]);
});

test("each kind of failure becomes the error the screens know", async () => {
  invoke.mockRejectedValueOnce({ kind: "offline" });
  await expect(tauriBridge.sync()).rejects.toBeInstanceOf(OfflineError);

  invoke.mockRejectedValueOnce({
    kind: "api",
    status: 503,
    body: { detail: "The email could not be sent." },
  });
  await expect(tauriBridge.request("POST", "/auth/resend-code")).rejects.toMatchObject({
    name: "ApiError",
    status: 503,
    message: "The email could not be sent.",
  });

  invoke.mockRejectedValueOnce({
    kind: "api",
    status: 422,
    body: { detail: [{ loc: ["body", "email"], msg: "Value error, Not an address" }] },
  });
  await expect(tauriBridge.request("POST", "/auth/signup")).rejects.toMatchObject({
    fields: { email: "Not an address" },
  });

  invoke.mockRejectedValueOnce({ kind: "local", message: "This computer's disk is full." });
  await expect(tauriBridge.saveFile("/me/export", "a.zip")).rejects.toThrow("disk is full");

  invoke.mockRejectedValueOnce("command not found");
  await expect(tauriBridge.getUser()).rejects.toThrow("Something went wrong in the app");
});

test("only an ended sign-in is announced, not a wrong password", async () => {
  const ended = vi.fn();
  window.addEventListener(SESSION_ENDED, ended);
  const refusal = { kind: "api", status: 401, body: { detail: "No" } };
  invoke.mockRejectedValueOnce(refusal);
  await expect(tauriBridge.signIn("asha@college.example", "x")).rejects.toBeInstanceOf(ApiError);
  expect(ended).not.toHaveBeenCalled();
  invoke.mockRejectedValueOnce(refusal);
  await expect(tauriBridge.sync()).rejects.toBeInstanceOf(ApiError);
  expect(ended).toHaveBeenCalledTimes(1);
  window.removeEventListener(SESSION_ENDED, ended);
});

test("an upload carries its details in a plain header, and a huge file is refused", async () => {
  const file = new File(["%PDF"], "Résumé.pdf", { type: "application/pdf" });
  await tauriBridge.upload("/resumes", file, { label: "Data" });
  const [command, bytes, options] = invoke.mock.calls[0];
  expect(command).toBe("upload");
  expect(bytes).toHaveLength(4);
  const header = (options?.headers as Record<string, string>)["x-upload"];
  expect(header).toMatch(/^[\x21-\x7e]+$/);
  expect(JSON.parse(decodeURIComponent(header))).toEqual({
    path: "/resumes",
    name: "Résumé.pdf",
    kind: "application/pdf",
    fields: { label: "Data" },
  });

  invoke.mockClear();
  Object.defineProperty(file, "size", { value: 21 * 1024 * 1024 });
  await expect(tauriBridge.upload("/resumes", file)).rejects.toThrow("under 20 MB");
  expect(invoke).not.toHaveBeenCalled();
});
