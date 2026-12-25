import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ApiError, OfflineError } from "@/lib/bridge";
import { SESSION_ENDED } from "@/lib/bridge/tauri";
import { today } from "@/lib/format";
import { App } from "./App";
import { answers, application, ASHA, COPY, fake, resetFake, SERVER, settings } from "./fake-bridge";
import { useSignOut, useUser } from "./user";

vi.mock("@/lib/bridge", async (original) => ({
  ...(await original<typeof import("@/lib/bridge")>()),
  bridge: (await import("./fake-bridge")).fake,
}));

vi.mock("@/screens/settings", () => ({
  SettingsScreen() {
    const user = useUser();
    const signOut = useSignOut();
    return (
      <>
        <p>Signed in as {user.email}</p>
        <button onClick={signOut}>Sign out</button>
      </>
    );
  },
}));

beforeEach(() => {
  resetFake();
  window.location.hash = "";
  window.scrollTo = vi.fn();
});
afterEach(() => vi.useRealTimers());

const title = (name: string) => screen.findByRole("heading", { level: 1, name });

function open() {
  const client = new QueryClient({ defaultOptions: { queries: { retryDelay: 0 } } });
  render(
    <QueryClientProvider client={client}>
      <App />
    </QueryClientProvider>,
  );
  return userEvent.setup();
}

function signedOut() {
  fake.getUser.mockResolvedValue(null);
}

// --- The way in -------------------------------------------------------------

test("the first launch asks for the server, then for signing in", async () => {
  fake.getServer.mockResolvedValue(null);
  signedOut();
  const user = open();
  await title("Connect to your server");
  await user.keyboard("{Enter}");
  const field = screen.getByLabelText("Server address");
  expect(field).toBeInvalid();
  expect(fake.setServer).not.toHaveBeenCalled();

  fake.setServer.mockRejectedValueOnce(new ApiError(0, "The app connects only over HTTPS."));
  await user.type(field, " http://tracker.example {Enter}");
  expect(await screen.findByText(/only over HTTPS/)).toBeVisible();
  expect(field).toHaveFocus();

  await user.clear(field);
  await user.type(field, "tracker.example{Enter}");
  await title("Sign in");
  expect(fake.setServer).toHaveBeenLastCalledWith("tracker.example");
  expect(screen.getByText("tracker.example")).toBeVisible();
});

test("signing in with the keyboard opens the openings", async () => {
  signedOut();
  const user = open();
  await title("Sign in");
  const email = screen.getByLabelText("Email");
  expect(email).toHaveFocus();
  expect(email).toHaveAttribute("autocomplete", "username");
  expect(screen.getByLabelText("Password")).toHaveAttribute("autocomplete", "current-password");
  await user.keyboard("{Enter}");
  expect(screen.getByText("Enter your email address.")).toBeVisible();
  expect(screen.getByText("Enter your password.")).toBeVisible();

  await user.type(email, "asha@college.example");
  await user.type(screen.getByLabelText("Password"), "correct horse{Enter}");
  await title("Openings");
  expect(fake.signIn).toHaveBeenCalledWith("asha@college.example", "correct horse");
  expect(fake.sync).toHaveBeenCalled();
});

test("a wrong password says so and keeps the email", async () => {
  signedOut();
  fake.signIn.mockRejectedValue(new ApiError(401, "The email or password is not right"));
  const user = open();
  await title("Sign in");
  await user.type(screen.getByLabelText("Email"), "asha@college.example");
  await user.type(screen.getByLabelText("Password"), "wrong{Enter}");
  expect(await screen.findByRole("alert")).toHaveTextContent("The email or password is not right");
  expect(screen.getByLabelText("Email")).toHaveValue("asha@college.example");
});

test("signing up goes from login to policy to code to the app", async () => {
  signedOut();
  const signUp = vi.fn((_body: unknown) => ({ message: "ok" }));
  const verify = vi.fn((_body: unknown) => ({ message: "Confirmed" }));
  answers["GET /privacy"] = () => ({ version: "7", text: "# What is stored\n\nYour email." });
  answers["POST /auth/signup"] = signUp;
  answers["POST /auth/verify-email"] = verify;

  const user = open();
  await title("Sign in");
  await user.click(screen.getByRole("button", { name: "Create an account" }));
  await title("Create your account");
  expect(screen.getByText("Only @college.example addresses can sign up.")).toBeVisible();
  await user.type(screen.getByLabelText("College email"), "asha@other.example");
  await user.type(screen.getByLabelText("Password"), "short{Enter}");
  expect(screen.getByText("Use your @college.example address.")).toBeVisible();
  expect(screen.getByText("Use 10 or more characters.")).toBeVisible();

  await user.clear(screen.getByLabelText("College email"));
  await user.type(screen.getByLabelText("College email"), "Asha@College.example");
  await user.type(screen.getByLabelText("Password"), "er but longer{Enter}");

  await title("Privacy policy");
  expect(await screen.findByRole("heading", { name: "What is stored" })).toBeVisible();
  await user.click(screen.getByRole("button", { name: "Create account" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Tick the box");
  expect(signUp).not.toHaveBeenCalled();
  await user.click(screen.getByRole("checkbox"));
  await user.click(screen.getByRole("button", { name: "Create account" }));

  await title("Confirm your email");
  expect(signUp).toHaveBeenCalledWith({
    email: "Asha@College.example",
    password: "shorter but longer",
    consent: true,
    consent_version: "7",
  });
  await user.click(screen.getByLabelText("Code"));
  await user.paste("123 456");
  await user.keyboard("{Enter}");
  await title("Openings");
  expect(verify).toHaveBeenCalledWith({ email: "Asha@College.example", code: "123456" });
});

test("the server's messages appear at their field, one step back if need be", async () => {
  signedOut();
  answers["GET /privacy"] = () => ({ version: "7", text: "Text" });
  answers["POST /auth/signup"] = () => {
    throw new ApiError(422, "Not an address", { email: "Not an address" });
  };
  const user = open();
  await title("Sign in");
  await user.click(screen.getByRole("button", { name: "Create an account" }));
  await user.type(await screen.findByLabelText("College email"), "asha@college.example");
  await user.type(screen.getByLabelText("Password"), "long enough here{Enter}");
  await user.click(await screen.findByRole("checkbox"));
  await user.click(screen.getByRole("button", { name: "Create account" }));
  await title("Create your account");
  expect(screen.getByLabelText("College email")).toBeInvalid();
  expect(screen.getByText("Not an address")).toBeVisible();
  expect(screen.getByLabelText("Password")).toHaveValue("long enough here");
});

test("a policy that changed meanwhile must be accepted again", async () => {
  signedOut();
  let version = 1;
  answers["GET /privacy"] = () => ({ version: String(version), text: `Text ${version}` });
  answers["POST /auth/signup"] = () => {
    version = 2;
    throw new ApiError(400, "The privacy policy has changed.");
  };
  const user = open();
  await title("Sign in");
  await user.click(screen.getByRole("button", { name: "Create an account" }));
  await user.type(await screen.findByLabelText("College email"), "asha@college.example");
  await user.type(screen.getByLabelText("Password"), "long enough here{Enter}");
  await user.click(await screen.findByRole("checkbox"));
  await user.click(screen.getByRole("button", { name: "Create account" }));
  expect(await screen.findByText("Text 2")).toBeVisible();
  expect(screen.getByRole("alert")).toHaveTextContent("has changed");
  expect(screen.getByRole("checkbox")).not.toBeChecked();
});

test("what the server says after the code is shown as it is", async () => {
  signedOut();
  const words = "Your email is confirmed. Choose “Forgot password” to set your password.";
  fake.signIn
    .mockRejectedValueOnce(new ApiError(403, "Confirm your email first."))
    .mockRejectedValueOnce(new ApiError(401, "The email or password is not right"));
  answers["POST /auth/verify-email"] = () => ({ message: words });
  const user = open();
  await title("Sign in");
  await user.type(screen.getByLabelText("Email"), "asha@college.example");
  await user.type(screen.getByLabelText("Password"), "correct horse{Enter}");
  await user.click(await screen.findByRole("button", { name: "Enter the code" }));
  await user.type(await screen.findByLabelText("Code"), "123456{Enter}");
  await title("Sign in");
  expect(screen.getByText(words)).toBeVisible();
  expect(screen.getByRole("button", { name: "Forgot password" })).toBeVisible();
});

test("an unconfirmed email leads from sign-in to the code", async () => {
  signedOut();
  fake.signIn.mockRejectedValueOnce(new ApiError(403, "Confirm your email first."));
  answers["POST /auth/resend-code"] = () => ({ message: "ok" });
  answers["POST /auth/verify-email"] = () => {
    throw new ApiError(400, "That code is not right");
  };
  const user = open();
  await title("Sign in");
  await user.type(screen.getByLabelText("Email"), "asha@college.example");
  await user.type(screen.getByLabelText("Password"), "correct horse{Enter}");
  await user.click(await screen.findByRole("button", { name: "Enter the code" }));
  await title("Confirm your email");
  await user.click(screen.getByRole("button", { name: "Send a new code" }));
  expect(await screen.findByText(/new code is on its way/)).toBeVisible();
  await user.type(screen.getByLabelText("Code"), "12{Enter}");
  expect(screen.getByText("Enter the 6 digits from the email.")).toBeVisible();
  await user.type(screen.getByLabelText("Code"), "3456{Enter}");
  expect(await screen.findByText("That code is not right")).toBeVisible();
});

test("a forgotten password is replaced with an emailed code", async () => {
  signedOut();
  const reset = vi.fn((_body: unknown) => ({ message: "ok" }));
  answers["POST /auth/forgot-password"] = () => ({ message: "ok" });
  answers["POST /auth/reset-password"] = reset;
  const user = open();
  await title("Sign in");
  await user.click(screen.getByRole("button", { name: "Forgot password" }));
  await user.type(await screen.findByLabelText("Email"), "asha@college.example{Enter}");
  await title("Choose a new password");
  await user.type(screen.getByLabelText("Code"), "123456");
  await user.type(screen.getByLabelText("New password"), "a new password{Enter}");
  await title("Sign in");
  expect(screen.getByText(/Your password is changed/)).toBeVisible();
  expect(screen.getByLabelText("Email")).toHaveValue("asha@college.example");
  expect(screen.getByLabelText("Password")).toHaveValue("");
  expect(reset).toHaveBeenCalledWith({
    email: "asha@college.example",
    code: "123456",
    new_password: "a new password",
  });
});

test("another server can be chosen before signing in", async () => {
  signedOut();
  const user = open();
  await title("Sign in");
  await user.click(screen.getByRole("button", { name: "Use another server" }));
  await title("Connect to your server");
});

test("trouble at the start can be retried", async () => {
  fake.getServer.mockRejectedValueOnce(new ApiError(0, "The app couldn't read its files."));
  const user = open();
  await title("The app couldn't start");
  expect(screen.getByText("The app couldn't read its files.")).toBeVisible();
  await user.click(screen.getByRole("button", { name: "Try again" }));
  await title("Openings");
});

// --- Signed in --------------------------------------------------------------

test("the navigation shows where you are, and Admin only to admins", async () => {
  const user = open();
  await title("Openings");
  const nav = screen.getByRole("navigation", { name: "Main" });
  const links = () =>
    within(nav)
      .getAllByRole("link")
      .map((link) => link.textContent);
  expect(links()).toEqual(["Openings", "Applications", "Profile", "Settings"]);
  expect(within(nav).getByRole("link", { name: "Openings" })).toHaveAttribute(
    "aria-current",
    "page",
  );
  await user.click(within(nav).getByRole("link", { name: "Profile" }));
  await title("Profile");
  expect(within(nav).getByRole("link", { name: "Profile" })).toHaveAttribute(
    "aria-current",
    "page",
  );

  act(() => {
    window.location.hash = "#/admin";
  });
  await title("Openings");
});

test("someone made an admin meanwhile sees Admin", async () => {
  answers["GET /me"] = () => ({ ...ASHA, role: "admin" });
  const user = open();
  await user.click(await screen.findByRole("link", { name: "Admin" }));
  await title("Admin");
});

test("starting offline goes straight to the lists, which say once how old they are", async () => {
  fake.sync.mockRejectedValue(new OfflineError());
  answers["GET /me"] = () => {
    throw new OfflineError();
  };
  const user = open();
  await title("Openings");
  expect(await screen.findByText(/the copy from 25 Dec 2026, 7:05 am/)).toBeVisible();
  expect(screen.getAllByText(/offline/i)).toHaveLength(1);
  expect(screen.getAllByRole("button", { name: "Try again" })).toHaveLength(1);
  await user.click(screen.getByRole("link", { name: "Applications" }));
  await title("Applications");
  expect(screen.getAllByRole("button", { name: "Try again" })).toHaveLength(1);

  fake.sync.mockResolvedValue(COPY);
  answers["GET /me"] = () => ASHA;
  await user.click(screen.getByRole("button", { name: "Try again" }));
  await waitFor(() => expect(screen.queryByText(/offline/i)).not.toBeInTheDocument());
});

test("it syncs at the start, every 30 minutes, and when the network returns", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  open();
  await title("Openings");
  await waitFor(() => expect(fake.sync).toHaveBeenCalledTimes(1));
  await act(() => vi.advanceTimersByTimeAsync(29 * 60_000));
  expect(fake.sync).toHaveBeenCalledTimes(1);
  await act(() => vi.advanceTimersByTimeAsync(2 * 60_000));
  expect(fake.sync).toHaveBeenCalledTimes(2);
  act(() => void window.dispatchEvent(new Event("online")));
  await waitFor(() => expect(fake.sync).toHaveBeenCalledTimes(3));
});

test("a server that is back is noticed without a click", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  fake.sync.mockRejectedValueOnce(new OfflineError());
  open();
  await screen.findByText(/^Offline\./);
  await act(() => vi.advanceTimersByTimeAsync(61_000));
  expect(screen.queryByText(/^Offline\./)).not.toBeInTheDocument();
});

test("an ended sign-in returns to the sign-in screen with the reason", async () => {
  answers["GET /me"] = () => {
    throw new ApiError(401, "Your sign-in has ended. Sign in again.");
  };
  open();
  await title("Sign in");
  expect(screen.getByText("Your sign-in has ended. Sign in again.")).toBeVisible();
});

test("an ended sign-in is noticed in the background sync and outside the query cache", async () => {
  fake.sync.mockRejectedValueOnce(new ApiError(401, "Ended while syncing."));
  const user = open();
  await title("Sign in");
  expect(screen.getByText("Ended while syncing.")).toBeVisible();

  await user.type(screen.getByLabelText("Email"), "asha@college.example");
  await user.type(screen.getByLabelText("Password"), "correct horse{Enter}");
  await title("Openings");
  const detail = new ApiError(401, "Ended while saving a file.");
  act(() => void window.dispatchEvent(new CustomEvent(SESSION_ENDED, { detail })));
  await title("Sign in");
  expect(screen.getByText("Ended while saving a file.")).toBeVisible();
});

test("signing out returns to sign-in, also when the server says nothing", async () => {
  window.location.hash = "#/settings";
  const user = open();
  expect(await screen.findByText("Signed in as asha@college.example")).toBeVisible();
  await user.click(screen.getByRole("button", { name: "Sign out" }));
  await title("Sign in");
  expect(fake.signOut).toHaveBeenCalledTimes(1);
  expect(screen.queryByRole("navigation")).not.toBeInTheDocument();
});

test("a sign-out that left something behind says what", async () => {
  fake.signOut.mockRejectedValue(new ApiError(0, "The old sign-in couldn't be removed."));
  window.location.hash = "#/settings";
  const user = open();
  await user.click(await screen.findByRole("button", { name: "Sign out" }));
  await title("Sign in");
  expect(screen.getByText("The old sign-in couldn't be removed.")).toBeVisible();
});

test("without a keyring the app says that the sign-in won't last", async () => {
  settings.set("session.temporary", "yes");
  const user = open();
  const words = await screen.findByText("You'll need to sign in again next time");
  await user.click(screen.getByRole("button", { name: "Close" }));
  expect(words).not.toBeInTheDocument();
});

test("a saved deadline is announced from the offline copy", async () => {
  fake.sync.mockRejectedValue(new OfflineError());
  fake.readOffline.mockResolvedValue({
    ...COPY,
    applications: [application({ deadline: today() })],
  });
  open();
  await waitFor(() => expect(fake.notify).toHaveBeenCalledTimes(1));
  expect(fake.notify.mock.calls[0][0]).toBe("Closes today: Data intern");
});

test("the saved server is only shown, never changed, by signing in", async () => {
  signedOut();
  open();
  await title("Sign in");
  expect(screen.getByText(SERVER.url.replace("https://", ""))).toBeVisible();
  expect(fake.setServer).not.toHaveBeenCalled();
});
