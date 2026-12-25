/** The window behind the toolbar button. */
import { APP_NAME } from "../shared/branding";
import { suggestResume } from "../shared/resume-choice";
import { originPattern, parseServerAddress } from "../shared/server-address";
import { PLATFORM_NAMES } from "../shared/sites";
import type { FieldResult, FillResult, Resume, State, Status, TabView } from "../shared/types";
import { ask, Refusal } from "./ask";
import { field, h } from "./dom";

const app = document.getElementById("app")!;

let tabId = -1;
let state: State;
let resumes: Resume[] = [];
let resumesProblem = "";
/** Null until the user picks one; "" means without a resume. */
let chosen: string | null = null;
let problem = "";
let recorded = "";
let recording = false;

function message(error: unknown): string {
  return error instanceof Error ? error.message : "Something went wrong. Try again.";
}

/** Runs what a button does: disables it meanwhile, then draws the outcome. */
async function run(button: HTMLButtonElement, label: string, work: () => Promise<void>): Promise<void> {
  const before = button.textContent;
  button.disabled = true;
  button.setAttribute("aria-busy", "true");
  button.textContent = label;
  problem = "";
  try {
    await work();
    await refresh();
  } catch (error) {
    if (error instanceof Refusal && error.signedOut) {
      await refresh();
      return;
    }
    problem = message(error);
    button.disabled = false;
    button.removeAttribute("aria-busy");
    button.textContent = before;
    showProblem(button);
  }
}

/** Beside the button, without drawing the rest again, so that nothing typed is lost. */
function showProblem(button: HTMLElement): void {
  document.getElementById("problem")?.remove();
  (button.closest(".row") ?? button).after(problemBox(problem));
}

function problemBox(text: string): HTMLElement {
  return h("p", { id: "problem", class: "box problem", role: "alert" }, text);
}

async function refresh(): Promise<void> {
  state = await ask("state", { tabId });
  if (state.email !== null && isForm(state.tab)) {
    try {
      resumes = await ask("resumes", {});
      resumesProblem = "";
    } catch (error) {
      if (error instanceof Refusal && error.signedOut) state = await ask("state", { tabId });
      resumes = [];
      resumesProblem = message(error);
    }
  }
  draw();
}

type FormView = Extract<TabView, { url: string }>;

function isForm(tab: TabView): tab is FormView {
  return tab.kind === "form" || tab.kind === "embedded";
}

function draw(): void {
  const focused = document.activeElement?.id;
  const signedIn = state.email !== null;
  const view = !state.server ? connectView() : signedIn ? signedInView() : signInView();
  app.replaceChildren(
    h(
      "header",
      {},
      h("h1", {}, APP_NAME),
      signedIn && h("button", { type: "button", class: "quiet", id: "sign-out", click: signOut }, "Sign out"),
    ),
    h("main", {}, ...view),
  );
  if (focused) document.getElementById(focused)?.focus();
}

function primary(id: string, text: string): HTMLButtonElement {
  return h("button", { type: "submit", class: "primary", id }, text);
}

// --- Connecting and signing in ----------------------------------------------

function connectView(): Node[] {
  const address = h("input", {
    id: "address",
    type: "text",
    inputmode: "url",
    autocomplete: "url",
    spellcheck: "false",
    value: state.draftServer,
    placeholder: "https://openings.example",
  });
  const button = primary("connect", "Connect");
  return [
    h(
      "form",
      {
        novalidate: true,
        submit: (event) => {
          event.preventDefault();
          const parsed = parseServerAddress(address.value, __ALLOW_LOCAL_SERVER__);
          if (!parsed.ok) {
            problem = parsed.message;
            return showProblem(button);
          }
          // Chrome's question can close this window, so the address is kept for the next time.
          // The question has to be asked before anything is waited for, or Chrome refuses it.
          void ask("draftServer", { address: address.value });
          const allowed = chrome.permissions.request({ origins: [originPattern(parsed.origin)] });
          void run(button, "Connecting", async () => {
            if (!(await allowed)) {
              throw new Error("Without that permission the extension cannot reach your server.");
            }
            await ask("setServer", { address: parsed.origin });
          });
        },
      },
      h("h2", {}, "Connect to your server"),
      h("p", { class: "muted" }, "Use the same address as in the desktop app. Chrome will ask you to allow it."),
      field("Server address", address),
      button,
    ),
  ];
}

function signInView(): Node[] {
  const email = h("input", {
    id: "email",
    type: "email",
    autocomplete: "username",
    placeholder: state.emailHint,
  });
  const password = h("input", { id: "password", type: "password", autocomplete: "current-password" });
  const button = primary("sign-in", "Sign in");
  return [
    h(
      "form",
      {
        novalidate: true,
        submit: (event) => {
          event.preventDefault();
          void run(button, "Signing in", async () => {
            if (!email.value.trim() || !password.value) {
              throw new Error("Enter your email address and password.");
            }
            await ask("signIn", { email: email.value, password: password.value });
          });
        },
      },
      h("h2", {}, "Sign in"),
      state.notice && h("p", { class: "box look", role: "status" }, state.notice),
      h("p", { class: "muted break" }, state.server ?? ""),
      field("Email", email),
      field("Password", password),
      button,
      h(
        "button",
        {
          type: "button",
          class: "quiet",
          id: "other-server",
          click: (event) =>
            void run(event.currentTarget as HTMLButtonElement, "Changing", async () => {
              await ask("forgetServer", {});
            }),
        },
        "Use a different server",
      ),
    ),
    h("p", { class: "muted" }, "New here? Create your account in the desktop app."),
  ];
}

function signOut(event: Event): void {
  void run(event.currentTarget as HTMLButtonElement, "Signing out", async () => {
    await ask("signOut", {});
    chosen = null;
    recorded = "";
    recording = false;
  });
}

// --- Signed in --------------------------------------------------------------

function signedInView(): Node[] {
  const { tab, pending } = state;
  const parts: Node[] = [];
  if (tab.kind === "off") {
    parts.push(
      h(
        "section",
        {},
        h("h2", {}, "Off on LinkedIn"),
        h(
          "p",
          {},
          "LinkedIn does not allow tools that fill in its pages, so the extension does nothing here. " +
            "If the opening leads to the company's own form, use it there.",
        ),
        h(
          "p",
          { class: "muted" },
          "To track this opening, copy its link and add it by hand in the desktop app.",
        ),
      ),
    );
  } else if (tab.kind === "unsupported") {
    parts.push(
      h(
        "section",
        {},
        h("h2", {}, "This site is not supported yet"),
        h("p", {}, "The extension fills application forms on Greenhouse, Lever and Google Forms."),
      ),
    );
  } else if (tab.kind === "embedded" || !tab.sent) {
    parts.push(fillView(tab));
  }
  if (recorded) {
    parts.push(h("section", {}, h("p", { class: "box done", role: "status" }, recorded)));
  } else if (pending) {
    parts.push(recordView(pending));
  } else if (isForm(tab)) {
    parts.push(recordView({ ...tab, resumeId: selectedResume() || null }));
  }
  return parts;
}

function selectedResume(): string {
  if (chosen !== null && (chosen === "" || resumes.some(({ id }) => id === chosen))) return chosen;
  const last = state.result?.resumeId;
  if (last && resumes.some(({ id }) => id === last)) return last;
  return (resumes.find((resume) => resume.is_default) ?? resumes[0])?.id ?? "";
}

function resumeSelect(id: string, selected: string, change?: (value: string) => void): HTMLSelectElement {
  const select = h(
    "select",
    { id, change: () => change?.(select.value) },
    ...resumes.map((resume) =>
      h(
        "option",
        { value: resume.id, selected: resume.id === selected },
        resume.is_default ? `${resume.label} (default)` : resume.label,
      ),
    ),
    h("option", { value: "", selected: selected === "" }, "No resume"),
  );
  return select;
}

function fillView(tab: FormView): HTMLElement {
  const selected = selectedResume();
  const suggestion = suggestResume(resumes, tab.role);
  const button = h(
    "button",
    { type: "button", class: "primary", id: "fill" },
    state.result ? "Fill again" : "Fill this form",
  );
  button.addEventListener("click", () => {
    // As above: Chrome only shows its question straight after the click.
    const allowed =
      tab.kind === "embedded"
        ? chrome.permissions.request({ origins: tab.frames.map(originPattern) })
        : Promise.resolve(true);
    void run(button, "Filling", async () => {
      if (!(await allowed)) {
        throw new Error("Without that permission the extension cannot reach the form in this page.");
      }
      recorded = "";
      await ask("fill", { tabId, resumeId: selectedResume() || null });
    });
  });
  return h(
    "section",
    {},
    h(
      "div",
      {},
      h("h2", { class: "break" }, tab.role || `${PLATFORM_NAMES[tab.platform]} form`),
      h(
        "p",
        { class: "muted break" },
        tab.organisation
          ? `${tab.organisation}, on ${PLATFORM_NAMES[tab.platform]}`
          : tab.role
            ? `On ${PLATFORM_NAMES[tab.platform]}`
            : "",
      ),
    ),
    resumesProblem
      ? problemBox(resumesProblem)
      : field(
          "Resume",
          resumeSelect("resume", selected, (value) => {
            chosen = value;
            draw();
          }),
          resumes.length === 0 ? "You have no saved resumes. Add one in the desktop app." : "",
        ),
    suggestion &&
      suggestion.resume.id !== selected &&
      h(
        "div",
        { class: "box", id: "suggestion" },
        h("p", { class: "break" }, suggestion.reason),
        h(
          "button",
          {
            type: "button",
            id: "use-suggestion",
            click: () => {
              chosen = suggestion.resume.id;
              draw();
              document.getElementById("resume")?.focus();
            },
          },
          "Use it",
        ),
      ),
    tab.kind === "embedded" &&
      h(
        "p",
        { class: "muted" },
        "This form comes from Greenhouse inside the company's page. Chrome will ask you to allow it.",
      ),
    button,
    state.result
      ? resultView(state.result)
      : h("p", { class: "muted" }, "You check everything and send it yourself."),
  );
}

const GROUPS: { status: Status; title: string }[] = [
  { status: "look", title: "Needs a look" },
  { status: "missing", title: "Missing" },
  { status: "yours", title: "Only you can answer" },
  { status: "optional", title: "Optional, left empty" },
  { status: "filled", title: "Filled" },
  { status: "kept", title: "Already answered by you" },
];

function resultView(result: FillResult): HTMLElement {
  const by = (status: Status) => result.fields.filter((item) => item.status === status);
  const count = (status: Status, title: string) =>
    h("div", { class: status }, h("dt", {}, title), h("dd", {}, String(by(status).length)));
  return h(
    "div",
    { class: "result", id: "result" },
    h(
      "p",
      { class: "unseen", role: "status" },
      `${by("filled").length} filled, ${by("look").length} to look at, ${by("missing").length} missing.`,
    ),
    h("dl", { class: "counts" }, count("filled", "Filled"), count("look", "Needs a look"), count("missing", "Missing")),
    resumeNote(result),
    ...GROUPS.map(({ status, title }) => {
      const items = by(status);
      if (items.length === 0) return null;
      const open = status === "look" || status === "missing";
      return h(
        "details",
        { open, "data-status": status },
        h("summary", {}, `${title} (${items.length})`),
        h("ul", {}, ...items.map(resultItem)),
      );
    }),
    h("p", { class: "muted" }, "Check every answer, then send the form yourself. On a form with more pages, fill each one."),
    h(
      "button",
      {
        type: "button",
        id: "clear",
        click: (event) =>
          void run(event.currentTarget as HTMLButtonElement, "Clearing", async () => {
            await ask("clear", { tabId });
          }),
      },
      "Clear the marks on the page",
    ),
  );
}

function resultItem(item: FieldResult): HTMLElement {
  return h("li", {}, h("p", {}, item.label), item.note && h("p", { class: "muted" }, item.note));
}

function resumeNote(result: FillResult): Node | null {
  if (result.resume === "attached") return h("p", {}, "Your resume is attached.");
  if (result.resume === "already-there") return h("p", {}, "A resume was already attached, so it was left as it is.");
  if (result.resume !== "by-hand" || !result.resumeId) return null;
  const { resumeId } = result;
  const box = h(
    "div",
    { class: "box look", id: "by-hand" },
    h("p", {}, "Attach your resume by hand: save it here, then choose it on the page."),
  );
  const get = h("button", { type: "button", id: "get-resume" }, "Get the resume");
  get.addEventListener("click", () => {
    void (async () => {
      get.disabled = true;
      try {
        const { filename, base64 } = await ask("resumeFile", { resumeId });
        const bytes = Uint8Array.from(atob(base64), (char) => char.charCodeAt(0));
        const href = URL.createObjectURL(new Blob([bytes], { type: "application/octet-stream" }));
        const link = h("a", { class: "button break", id: "save-resume", href, download: filename }, `Save ${filename}`);
        get.replaceWith(link);
        link.focus();
      } catch (error) {
        get.disabled = false;
        box.append(h("p", { role: "alert" }, message(error)));
      }
    })();
  });
  box.append(get);
  return box;
}

// --- After the user has sent the form ---------------------------------------

function recordView(form: {
  url: string;
  organisation: string;
  role: string;
  resumeId: string | null;
}): HTMLElement {
  const here =
    isForm(state.tab) &&
    state.tab.url === form.url &&
    !(state.tab.kind === "form" && state.tab.sent);
  const about = [form.role, form.organisation].filter(Boolean).join(", ");
  if (!recording) {
    return h(
      "section",
      {},
      h("h2", {}, here ? "After you send it" : "Did you send this form?"),
      !here && h("p", { class: "break" }, about || form.url),
      h(
        "div",
        { class: "row" },
        h(
          "button",
          {
            type: "button",
            id: "submitted",
            click: () => {
              recording = true;
              draw();
              document.getElementById("organisation")?.focus();
            },
          },
          "I submitted it",
        ),
        !here &&
          h(
            "button",
            {
              type: "button",
              class: "quiet",
              id: "not-submitted",
              click: (event) =>
                void run(event.currentTarget as HTMLButtonElement, "Removing", async () => {
                  await ask("dismiss", { url: form.url });
                }),
            },
            "No, I did not",
          ),
      ),
    );
  }
  const organisation = h("input", { id: "organisation", type: "text", value: form.organisation, maxlength: "200" });
  const role = h("input", { id: "role", type: "text", value: form.role, maxlength: "200" });
  const resume = resumeSelect("used-resume", form.resumeId ?? "");
  const button = primary("record", "Record it");
  return h(
    "section",
    {},
    h(
      "form",
      {
        novalidate: true,
        submit: (event) => {
          event.preventDefault();
          void run(button, "Recording", async () => {
            if (!organisation.value.trim() || !role.value.trim()) {
              throw new Error("Enter the organisation and the role.");
            }
            await ask("record", {
              url: form.url,
              organisation: organisation.value,
              role: role.value,
              resumeId: resume.value || null,
            });
            recorded = `Recorded: ${role.value.trim()}, ${organisation.value.trim()}. It is now in your applications.`;
            recording = false;
          });
        },
      },
      h("h2", {}, "Record your application"),
      h("p", { class: "muted" }, "Only after you have sent the form yourself."),
      field("Organisation", organisation),
      field("Role", role),
      field("Resume you used", resume),
      h(
        "div",
        { class: "row" },
        button,
        h(
          "button",
          {
            type: "button",
            id: "cancel-record",
            click: () => {
              recording = false;
              draw();
              document.getElementById("submitted")?.focus();
            },
          },
          "Cancel",
        ),
      ),
    ),
  );
}

async function start(): Promise<void> {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  tabId = tab?.id ?? -1;
  await refresh();
}

start().catch((error: unknown) => app.replaceChildren(h("main", {}, problemBox(message(error)))));
