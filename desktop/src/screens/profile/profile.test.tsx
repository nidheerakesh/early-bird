import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ApiError, OfflineError } from "@/lib/bridge";
import type { ProfileData, Resume } from "@/lib/types";
import { answers, fakeBridge, resetServer, sent } from "@/screens/settings/fake-server";
import { show } from "@/screens/settings/testing";
import { toData } from "./form";
import { fileProblem } from "./resumes";

vi.mock("@/lib/bridge", async (original) => ({
  ...(await original<typeof import("@/lib/bridge")>()),
  bridge: (await import("@/screens/settings/fake-server")).fakeBridge,
}));

const saved: ProfileData = {
  contact: {
    first_name: "Asha",
    last_name: "Menon",
    phone: "",
    email: "",
    city: "Kochi",
    state: "",
    country: "",
  },
  batch_year: 2028,
  branch: "Computer Science and Engineering",
  semester: 5,
  cpi: 8.4,
  interests: ["software"],
  education: [
    {
      institution: "Example Institute",
      degree: "B.Tech",
      field: "",
      start_year: 2024,
      end_year: 2028,
      score: "",
    },
  ],
  skills: ["Python"],
  projects: [{ title: "Bus timetable", description: "", link: "" }],
  links: { linkedin: "", github: "https://code.example/asha", portfolio: "", other: "" },
  answers: [{ question: "What is your notice period?", answer: "None" }],
};
let server: ProfileData;

beforeEach(() => {
  resetServer();
  server = structuredClone(saved);
  answers.set("GET /profile", () => server);
  answers.set("PUT /profile", (body) => (server = body as ProfileData));
  answers.set("GET /openings", () => ({ items: [], total: 0, hidden_ineligible: 0 }));
});

const field = (name: string | RegExp) => screen.findByRole("textbox", { name });
const tab = (name: RegExp) =>
  within(screen.getByRole("navigation", { name: "Profile" })).getByRole("link", { name });
const save = () => userEvent.click(screen.getByRole("button", { name: "Save changes" }));

async function replaceText(name: string, text: string) {
  const input = await field(name);
  await userEvent.clear(input);
  if (text) await userEvent.type(input, text);
}

describe("saving", () => {
  test("edits in several sections are saved together and nothing else changes", async () => {
    show("/profile/studies");
    await replaceText("CPI", "8.75");
    await userEvent.click(tab(/Contact/));
    await replaceText("City", "Kottayam");
    expect(screen.getByText("Unsaved changes in Studies and Contact")).toBeVisible();
    await userEvent.click(tab(/Studies/));
    expect(await field("CPI")).toHaveValue("8.75");
    await save();
    await screen.findByText("Profile saved");
    expect(sent("PUT", "/profile")).toEqual([
      { ...saved, cpi: 8.75, contact: { ...saved.contact, city: "Kottayam" } },
    ]);
    expect(screen.queryByText(/Unsaved changes/)).not.toBeInTheDocument();
  });

  test("a part changed on another device meanwhile is kept", async () => {
    show("/profile/studies");
    await replaceText("Current semester", "6");
    server = { ...server, skills: ["Python", "Rust"] };
    await save();
    await screen.findByText("Profile saved");
    expect(server.skills).toEqual(["Python", "Rust"]);
    expect(server.semester).toBe(6);
  });

  test("emptied numbers are saved as not given", async () => {
    show("/profile/studies");
    await replaceText("Batch year", "");
    await save();
    await screen.findByText("Profile saved");
    expect(server.batch_year).toBeNull();
  });

  test("the server's message shows next to its field, in the right section", async () => {
    answers.set("PUT /profile", () => {
      throw new ApiError(422, "Check this year", { "education.0.start_year": "Check this year" });
    });
    show("/profile/education");
    await replaceText("Start year", "2025");
    await userEvent.click(tab(/Contact/));
    await replaceText("City", "Delhi");
    await save();
    const year = await field("Start year");
    await waitFor(() => expect(year).toHaveFocus());
    expect(year).toHaveAccessibleDescription(/Check this year/);
    expect(tab(/Education/)).toHaveTextContent("needs a fix");
    expect(year).toHaveValue("2025");
  });

  test("a failed save keeps what was typed", async () => {
    answers.set("PUT /profile", () => {
      throw new ApiError(500, "Something went wrong on the server.");
    });
    show("/profile/contact");
    await replaceText("City", "Delhi");
    await save();
    expect(await screen.findByRole("alert")).toHaveTextContent("Something went wrong");
    expect(await field("City")).toHaveValue("Delhi");
    expect(screen.getByRole("button", { name: "Save changes" })).toBeEnabled();
  });

  test("numbers that make no sense are stopped before sending", async () => {
    show("/profile/studies");
    await replaceText("CPI", "84");
    await save();
    expect(await field("CPI")).toHaveAccessibleDescription(/from 0 to 10/);
    expect(sent("PUT", "/profile")).toEqual([]);
  });
});

describe("unsaved changes", () => {
  test("leaving asks first, and staying keeps the edits", async () => {
    show("/profile/contact");
    await replaceText("City", "Delhi");
    await userEvent.click(screen.getByRole("link", { name: "Openings" }));
    const dialog = await screen.findByRole("dialog", { name: "Leave without saving?" });
    await userEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(await field("City")).toHaveValue("Delhi");
    await userEvent.click(screen.getByRole("link", { name: "Openings" }));
    await userEvent.click(screen.getByRole("button", { name: "Leave without saving" }));
    expect(await screen.findByText("Openings list")).toBeVisible();
    act(() => void (window.location.hash = "#/profile/contact"));
    expect(await field("City")).toHaveValue("Kochi");
  });

  test("edits left with the back button are there on return", async () => {
    show("/profile/contact");
    await replaceText("City", "Delhi");
    act(() => void (window.location.hash = "#/openings"));
    await screen.findByText("Openings list");
    act(() => void (window.location.hash = "#/profile/contact"));
    expect(await field("City")).toHaveValue("Delhi");
    await userEvent.click(screen.getByRole("button", { name: "Discard" }));
    expect(await field("City")).toHaveValue("Kochi");
  });

  test("nothing is asked when nothing changed", async () => {
    show("/profile/contact");
    await field("City");
    await userEvent.click(screen.getByRole("link", { name: "Openings" }));
    expect(await screen.findByText("Openings list")).toBeVisible();
  });
});

describe("lists", () => {
  test("skills are added with Enter, commas or by leaving the field, without repeats", async () => {
    show("/profile/skills");
    const input = await field("Add a skill");
    await userEvent.type(input, "Rust, python, Go{Enter}");
    await userEvent.type(input, "Linux");
    await userEvent.click(tab(/Contact/));
    await screen.findByText("Unsaved changes in Skills");
    await save();
    await screen.findByText("Profile saved");
    expect(server.skills).toEqual(["Python", "Rust", "Go", "Linux"]);
  });

  test("rows can be added and removed, and empty ones are not saved", async () => {
    show("/profile/projects");
    await userEvent.click(await screen.findByRole("button", { name: "Add project" }));
    const second = screen.getByRole("group", { name: "Project 2" });
    expect(within(second).getByRole("textbox", { name: "Title" })).toHaveFocus();
    await userEvent.type(within(second).getByRole("textbox", { name: "Title" }), "Mess menu");
    await userEvent.click(screen.getByRole("button", { name: "Add project" }));
    await userEvent.click(screen.getByRole("button", { name: "Remove project 1" }));
    await save();
    await screen.findByText("Profile saved");
    expect(server.projects).toEqual([{ title: "Mess menu", description: "", link: "" }]);
  });

  test("common questions are offered with an empty answer, and need one to be saved", async () => {
    show("/profile/answers");
    expect(
      screen.queryByRole("button", { name: "Answer: What is your notice period?" }),
    ).not.toBeInTheDocument();
    await userEvent.click(
      await screen.findByRole("button", { name: "Answer: Are you willing to relocate?" }),
    );
    const added = screen.getByRole("group", { name: "Answer 2" });
    const answer = within(added).getByRole("textbox", { name: "Your answer" });
    expect(answer).toHaveValue("");
    expect(answer).toHaveFocus();
    await save();
    expect(answer).toHaveAccessibleDescription(/Enter your answer/);
    expect(sent("PUT", "/profile")).toEqual([]);
    await userEvent.type(answer, "Yes");
    await save();
    await screen.findByText("Profile saved");
    expect(server.answers?.[1]).toEqual({
      question: "Are you willing to relocate?",
      answer: "Yes",
    });
  });
});

test("offline, the profile stays readable and cannot be edited", async () => {
  show("/profile/contact");
  const city = await field("City");
  await userEvent.type(city, "!");
  answers.set("GET /profile", () => {
    throw new OfflineError();
  });
  await save();
  expect(await screen.findByText("You are offline")).toBeVisible();
  expect(city).toBeDisabled();
  expect(city).toHaveValue("Kochi!");
  await userEvent.click(screen.getByRole("button", { name: "Discard" }));
});

test("typed text that is not a number is never turned into one", () => {
  expect(toData({ cpi: "eight" }).errors.cpi).toMatch(/Enter a number/);
  expect(toData({ semester: "5.5" }).errors.semester).toMatch(/whole number/);
  expect(toData({ cpi: "8,25" }).data.cpi).toBe(8.25);
  expect(
    toData({
      education: [
        { institution: "", degree: "", field: "", start_year: "2024", end_year: "2020", score: "" },
      ],
    }).errors["education.0.end_year"],
  ).toMatch(/before the start/);
});

describe("resumes", () => {
  const resume = (id: string, label: string, is_default: boolean): Resume => ({
    id,
    label,
    filename: `${label.toLowerCase()}.pdf`,
    content_type: "application/pdf",
    size: 200_000,
    is_default,
    created_at: "2026-12-10T08:00:00Z",
  });
  beforeEach(() => {
    answers.set("GET /resumes", () => [
      resume("a", "Backend", true),
      resume("b", "Research", false),
    ]);
  });

  test("a file is uploaded with its label, or with its name as the label", async () => {
    show("/profile/resumes");
    const file = new File(["%PDF"], "asha.pdf", { type: "application/pdf" });
    await userEvent.upload(await screen.findByLabelText("File"), file);
    await userEvent.click(screen.getByRole("button", { name: "Upload resume" }));
    await screen.findByText("Resume uploaded");
    expect(fakeBridge.upload).toHaveBeenCalledWith("/resumes", file, { label: "asha" });
  });

  test("wrong types and large files are refused before sending", () => {
    expect(fileProblem(new File(["x"], "photo.png"))).toMatch(/PDF or Word/);
    const big = new File(["x"], "cv.pdf");
    Object.defineProperty(big, "size", { value: 6 * 1024 * 1024 });
    expect(fileProblem(big)).toBe("This file is 6.0 MB. The limit is 5 MB.");
    expect(fileProblem(new File(["x"], "CV.DOCX"))).toBeNull();
  });

  test("default, rename and download", async () => {
    answers.set("PATCH /resumes/b", () => ({}));
    show("/profile/resumes");
    await userEvent.click(await screen.findByRole("button", { name: "Make default: Research" }));
    await screen.findByText("Research is now the default");
    await userEvent.click(screen.getByRole("button", { name: "Rename Research" }));
    const label = within(screen.getByRole("dialog")).getByRole("textbox", { name: "Label" });
    await userEvent.clear(label);
    await userEvent.type(label, "Labs{Enter}");
    await screen.findByText("Resume renamed");
    expect(sent("PATCH", "/resumes/b")).toEqual([{ is_default: true }, { label: "Labs" }]);
    await userEvent.click(screen.getByRole("button", { name: "Download Backend" }));
    expect(fakeBridge.saveFile).toHaveBeenCalledWith("/resumes/a/file", "backend.pdf");
  });

  test("deleting needs a confirmation", async () => {
    answers.set("DELETE /resumes/a", () => undefined);
    show("/profile/resumes");
    await userEvent.click(await screen.findByRole("button", { name: "Delete Backend" }));
    expect(sent("DELETE", "/resumes/a")).toHaveLength(0);
    await userEvent.click(screen.getByRole("button", { name: "Delete resume" }));
    await screen.findByText("Resume deleted");
    expect(sent("DELETE", "/resumes/a")).toHaveLength(1);
  });
});
