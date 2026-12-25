import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { fake, resetFake } from "./fake-bridge";
import { Markdown } from "./markdown";

vi.mock("@/lib/bridge", async (original) => ({
  ...(await original<typeof import("@/lib/bridge")>()),
  bridge: (await import("./fake-bridge")).fake,
}));

beforeEach(resetFake);

test("headings, lists, tables and bold text are shown as such", () => {
  render(
    <Markdown
      text={
        "# Policy\n\nFirst line\nsame paragraph with **bold** and `code`.\n\n" +
        "- one\n- two\n  goes on\n\n1. first\n\n| What | Why |\n| --- | --- |\n| Email | Sign-in |"
      }
    />,
  );
  expect(screen.getByRole("heading", { name: "Policy" })).toBeVisible();
  expect(screen.getByText(/First line same paragraph with/)).toBeVisible();
  expect(screen.getByText("bold").tagName).toBe("STRONG");
  expect(screen.getAllByRole("listitem").map((item) => item.textContent)).toEqual([
    "one",
    "two goes on",
    "first",
  ]);
  expect(screen.getByRole("columnheader", { name: "Why" })).toBeVisible();
  expect(screen.getAllByRole("cell").map((cell) => cell.textContent)).toEqual(["Email", "Sign-in"]);
});

test("HTML stays text and only web links work", async () => {
  const { container } = render(
    <Markdown
      text={
        "<img src=x onerror=alert(1)> <script>alert(1)</script>\n\n" +
        "[site](https://policy.example/a) [bad](javascript:alert) [mail](mailto:a@b.example)"
      }
    />,
  );
  expect(container.querySelector("img, script")).toBeNull();
  expect(screen.getByText(/<script>/)).toBeVisible();
  const links = screen.getAllByRole("link");
  expect(links.map((link) => link.textContent)).toEqual(["site"]);
  await userEvent.click(links[0]);
  expect(fake.openLink).toHaveBeenCalledWith("https://policy.example/a");
});
