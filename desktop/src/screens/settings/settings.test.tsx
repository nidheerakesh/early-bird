import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ApiError, OfflineError } from "@/lib/bridge";
import type { Forwarding } from "@/lib/types";
import { gmailSearch, isGoogleLink } from "./alerts";
import { Markdown } from "./markdown";
import { answers, fakeBridge, resetServer, sent, student } from "./fake-server";
import { show } from "./testing";

vi.mock("@/lib/bridge", async (original) => ({
  ...(await original<typeof import("@/lib/bridge")>()),
  bridge: (await import("@/screens/settings/fake-server")).fakeBridge,
}));

beforeEach(resetServer);
afterEach(() => vi.useRealTimers());

describe("general", () => {
  test("the theme is applied and remembered, also offline", async () => {
    answers.set("GET /me", () => {
      throw new OfflineError();
    });
    show("/settings");
    await screen.findByText("You are offline");
    await userEvent.click(screen.getByRole("radio", { name: "Dark" }));
    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(fakeBridge.setSetting).toHaveBeenCalledWith("theme", "dark");
  });

  test("the morning email is off until turned on", async () => {
    let me = student;
    answers.set("GET /me", () => me);
    answers.set("PATCH /me", (body) => (me = { ...me, ...(body as object) }));
    show("/settings");
    const box = await screen.findByRole("checkbox", { name: "Email me each morning" });
    expect(box).not.toBeChecked();
    await userEvent.click(box);
    await waitFor(() => expect(box).toBeChecked());
    expect(sent("PATCH", "/me")).toEqual([{ digest_enabled: true }]);
  });

  test("the server address is shown", async () => {
    show("/settings");
    expect(await screen.findByText("https://openings.example")).toBeVisible();
  });
});

describe("account", () => {
  beforeEach(() => answers.set("GET /me/sessions", () => []));

  test("a personal email is added with a code, then removed", async () => {
    let me = student;
    answers.set("GET /me", () => me);
    answers.set("POST /me/personal-email", () => ({ message: "Sent" }));
    answers.set("POST /me/personal-email/verify", (body) => {
      if ((body as { code: string }).code !== "123456") {
        throw new ApiError(400, "That code is wrong or has expired.");
      }
      return (me = { ...me, personal_email: "asha@mail.example" });
    });
    answers.set("DELETE /me/personal-email", () => (me = { ...me, personal_email: null }));
    show("/settings/account");
    await userEvent.type(
      await screen.findByRole("textbox", { name: "Personal email" }),
      "asha@mail.example",
    );
    await userEvent.click(screen.getByRole("button", { name: "Send code" }));
    const code = await screen.findByRole("textbox", { name: "Code" });
    await userEvent.type(code, "111111{Enter}");
    expect(await screen.findByText("That code is wrong or has expired.")).toBeVisible();
    await userEvent.clear(code);
    await userEvent.type(code, "123456{Enter}");
    expect(await screen.findByText("asha@mail.example")).toBeVisible();
    await userEvent.click(screen.getByRole("button", { name: "Remove" }));
    const dialog = screen.getByRole("dialog", { name: "Remove your personal email?" });
    await userEvent.click(within(dialog).getByRole("button", { name: "Remove" }));
    expect(await screen.findByRole("textbox", { name: "Personal email" })).toHaveValue("");
  });

  test("a new password has to be typed twice, and a wrong current one is explained", async () => {
    let wrong = true;
    answers.set("POST /me/password", () => {
      if (wrong) throw new ApiError(400, "The current password is wrong.");
    });
    show("/settings/account");
    await userEvent.type(await screen.findByLabelText("Current password"), "old password");
    await userEvent.type(screen.getByLabelText("New password"), "a longer password");
    await userEvent.type(screen.getByLabelText("New password again"), "a longer passwort");
    const submit = screen.getByRole("button", { name: "Change password" });
    await userEvent.click(submit);
    expect(screen.getByText("The two new passwords are different")).toBeVisible();
    expect(sent("POST", "/me/password")).toEqual([]);
    await userEvent.type(screen.getByLabelText("New password again"), "{Backspace}d");
    await userEvent.click(submit);
    expect(await screen.findByText("The current password is wrong.")).toBeVisible();
    wrong = false;
    await userEvent.click(submit);
    await screen.findByText("Password changed");
    expect(screen.getByLabelText("New password")).toHaveValue("");
  });

  test("other devices can be ended, this one cannot", async () => {
    const session = {
      client: "desktop",
      created_at: "2026-12-20T05:00:00Z",
      last_used_at: "2026-12-24T05:00:00Z",
    };
    answers.set("GET /me/sessions", () => [
      { ...session, id: "s2", label: "Old laptop", is_current: false },
      { ...session, id: "s1", label: "My laptop", is_current: true },
    ]);
    answers.set("DELETE /me/sessions/s2", () => undefined);
    show("/settings/account");
    await userEvent.click(await screen.findByRole("button", { name: "End Old laptop" }));
    await screen.findByText("Old laptop was signed out");
    expect(screen.queryByRole("button", { name: "End My laptop" })).not.toBeInTheDocument();
    expect(screen.getByText("This device")).toBeVisible();
  });
});

describe("delete account", () => {
  test("needs the password, says what goes and what backups keep, then signs out", async () => {
    answers.set("POST /me/delete", (body) => {
      if ((body as { password: string }).password !== "right password") {
        throw new ApiError(400, "That password is wrong.");
      }
    });
    show("/settings/delete");
    expect(await screen.findByText(/Encrypted backups .* limited time/)).toBeVisible();
    await userEvent.click(screen.getByRole("button", { name: "Delete my account" }));
    const password = screen.getByLabelText("Password");
    await userEvent.type(password, "wrong{Enter}");
    expect(await screen.findByText("That password is wrong.")).toBeVisible();
    expect(fakeBridge.signOut).not.toHaveBeenCalled();
    await userEvent.clear(password);
    await userEvent.type(password, "right password{Enter}");
    await waitFor(() => expect(fakeBridge.signOut).toHaveBeenCalled());
  });
});

describe("privacy and data", () => {
  test("everything can be exported to a file", async () => {
    answers.set("GET /privacy", () => ({ version: "2", text: "# Policy\n\nHello" }));
    show("/settings/privacy");
    expect(await screen.findByText("Hello")).toBeVisible();
    await userEvent.click(screen.getByRole("button", { name: "Export my data" }));
    await screen.findByText("Export saved");
    expect(fakeBridge.saveFile).toHaveBeenCalledWith(
      "/me/export",
      expect.stringMatching(/-export-\d{4}-\d\d-\d\d\.zip$/),
    );
  });

  test("Markdown never becomes HTML, and only web links can be opened", async () => {
    const { container } = render(
      <Markdown
        source={
          "Intro **bold** <img src=x onerror=alert(1)>\n\n- one\n  goes on\n- two\n\n" +
          "1. first\n\n[site](https://college.example/a) [bad](javascript:alert)"
        }
      />,
    );
    expect(container.querySelector("img, script, a")).toBeNull();
    expect(container).toHaveTextContent("<img src=x onerror=alert(1)>");
    expect(container.querySelector("strong")).toHaveTextContent("bold");
    expect(container.querySelectorAll("ul li")).toHaveLength(2);
    expect(container.querySelectorAll("ol li")).toHaveLength(1);
    expect(screen.queryByRole("button", { name: "bad" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "site" }));
    expect(fakeBridge.openLink).toHaveBeenCalledWith("https://college.example/a");
  });
});

describe("job alerts guide", () => {
  const start: Forwarding = {
    available: true,
    address: "alerts+abc123@mail.example",
    confirmation_code: null,
    confirmation_url: null,
    last_received_at: null,
    senders: [
      { name: "LinkedIn", domains: ["linkedin.com"] },
      { name: "Unstop", domains: ["unstop.com", "unstop.news"] },
    ],
  };
  let state: Forwarding;
  beforeEach(() => {
    state = start;
    answers.set("GET /alerts/forwarding", () => state);
  });

  test("the address and the filter text can be copied", async () => {
    const user = userEvent.setup();
    show("/settings/alerts");
    await user.click(
      await screen.findByRole("button", { name: "Copy your private forwarding address" }),
    );
    expect(await navigator.clipboard.readText()).toBe("alerts+abc123@mail.example");
    await user.click(screen.getByRole("button", { name: "Copy search text for the filter" }));
    expect(await navigator.clipboard.readText()).toBe(gmailSearch(start.senders));
  });

  test("the filter names only the listed senders and leaves out sign-in codes", () => {
    expect(gmailSearch(start.senders)).toMatch(
      /^from:\(linkedin\.com OR unstop\.com OR unstop\.news\) -subject:\(password .*\)$/,
    );
    expect(gmailSearch([])).toBe("");
  });

  test("Gmail's code shows up by itself, then the last alert", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    show("/settings/alerts");
    expect(await screen.findByText("No alert received yet")).toBeVisible();
    state = {
      ...start,
      confirmation_code: "123456789",
      confirmation_url: "https://mail-settings.google.com/mail/vf-abc",
    };
    await act(() => vi.advanceTimersByTimeAsync(20_000));
    expect(await screen.findByText("123456789")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Gmail’s confirmation page" }));
    expect(fakeBridge.openLink).toHaveBeenCalledWith(state.confirmation_url);

    state = { ...start, last_received_at: "2026-12-25T02:00:00Z" };
    await act(() => vi.advanceTimersByTimeAsync(20_000));
    expect((await screen.findAllByText(/Last alert received 25 Dec 2026/)).length).toBe(2);
    const asked = sent("GET", "/alerts/forwarding").length;
    await act(() => vi.advanceTimersByTimeAsync(60_000));
    expect(sent("GET", "/alerts/forwarding")).toHaveLength(asked);
  });

  test("a confirmation link that does not lead to Google is not offered", () => {
    expect(isGoogleLink("https://mail.google.com/mail/vf-1")).toBe(true);
    expect(isGoogleLink("https://google.com.bad.example/vf")).toBe(false);
    expect(isGoogleLink("http://mail.google.com/vf")).toBe(false);
    expect(isGoogleLink(null)).toBe(false);
  });

  test("a server without a mailbox says so", async () => {
    state = { ...start, available: false, address: null, senders: [] };
    show("/settings/alerts");
    expect(await screen.findByText("Not available on this server")).toBeVisible();
    expect(screen.queryByText(/Add your forwarding address/)).not.toBeInTheDocument();
  });

  test("the address is reset only after confirming", async () => {
    state = { ...start, last_received_at: "2026-12-25T02:00:00Z" };
    answers.set(
      "POST /alerts/forwarding/reset",
      () => (state = { ...state, address: "alerts+new@mail.example" }),
    );
    show("/settings/alerts");
    await userEvent.click(await screen.findByRole("button", { name: "Reset address" }));
    expect(sent("POST", "/alerts/forwarding/reset")).toHaveLength(0);
    const dialog = screen.getByRole("dialog");
    await userEvent.click(within(dialog).getByRole("button", { name: "Reset address" }));
    expect(await screen.findByText("alerts+new@mail.example")).toBeVisible();
    expect(screen.getByText(/Your address changed/)).toBeVisible();
  });
});
