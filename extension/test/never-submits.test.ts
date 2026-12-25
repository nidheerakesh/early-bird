/** The promise that matters most, checked in the source and in what is built from it. */
import { mkdtempSync, readdirSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { JSDOM } from "jsdom";
import { afterAll, describe, expect, it } from "vitest";
import { buildExtension } from "../build.mjs";
import { mayPress, press } from "../src/content/act";

const SRC = join(import.meta.dirname, "../src");
const out = mkdtempSync(join(tmpdir(), "extension-"));
await buildExtension({ out });
afterAll(() => rmSync(out, { recursive: true, force: true }));

const sources = readdirSync(SRC, { recursive: true, encoding: "utf8" })
  .filter((file) => file.endsWith(".ts"))
  .map((file) => ({ file, text: readFileSync(join(SRC, file), "utf8") }));
const built = ["background.js", "content.js", "popup.js"].map((file) => ({
  file,
  text: readFileSync(join(out, file), "utf8"),
}));

/** Every way a script can send a form, or act as if a key was pressed. */
const SENDING = [
  /\bsubmit\s*\(/,
  /requestSubmit/,
  /\[\s*["'`](submit|requestSubmit|click)["'`]\s*\]/,
  /KeyboardEvent/,
  /["'`](Enter|NumpadEnter|keydown|keypress|keyup)["'`]/,
  /keyCode/,
  /new\s+SubmitEvent/,
  /new\s+Event\(\s*["'`]submit/,
  /execCommand/,
  /formaction/i,
];
/** Ways for page text to turn into markup or code. */
const MARKUP = [
  /innerHTML/,
  /outerHTML/,
  /insertAdjacentHTML/,
  /document\.write/,
  /\beval\s*\(/,
  /new\s+Function/,
  /DOMParser/,
  /createContextualFragment/,
];

describe("the source", () => {
  it("is all here", () => expect(sources.length).toBeGreaterThan(20));

  it.each([...sources, ...built])("$file has no way to send a form", ({ text }) => {
    for (const pattern of SENDING) expect(text).not.toMatch(pattern);
  });

  it.each([...sources, ...built])("$file never turns text into markup", ({ text }) => {
    for (const pattern of MARKUP) expect(text).not.toMatch(pattern);
  });

  it("presses things in one place only", () => {
    const pressing = sources.filter(({ text }) => /\.click\s*\(/.test(text));
    expect(pressing.map(({ file }) => file)).toEqual([join("content", "act.ts")]);
    expect(pressing[0]!.text.match(/\.click\s*\(/g)).toHaveLength(1);
    expect(built.find(({ file }) => file === "content.js")!.text.match(/\.click\s*\(/g)).toHaveLength(1);
  });

  it("talks to a server only from the background", () => {
    const talking = sources.filter(({ text }) => /\bfetch\s*\(|XMLHttpRequest|WebSocket|sendBeacon/.test(text));
    expect(talking.map(({ file }) => file)).toEqual([join("background", "api.ts")]);
  });
});

describe("what may be pressed", () => {
  const { window } = new JSDOM(`
    <button id="b1">Next</button><input type="submit" id="b2"><a id="b3" href="#">x</a>
    <div role="button" id="b4">Submit</div><input type="image" id="b5">
    <button id="b6"><span role="option" id="b7">x</span></button><p id="b8">x</p>
    <div role="radio" id="ok1"></div><input type="checkbox" id="ok2"><div role="option" id="ok3"></div>`);
  const get = (id: string) => window.document.getElementById(id)!;

  it.each(["b1", "b2", "b3", "b4", "b5", "b6", "b7", "b8"])("refuses %s", (id) => {
    let clicks = 0;
    get(id).addEventListener("click", () => clicks++);
    expect(mayPress(get(id))).toBe(false);
    expect(() => press(get(id))).toThrow();
    expect(clicks).toBe(0);
  });

  it.each(["ok1", "ok2", "ok3"])("allows %s", (id) => expect(mayPress(get(id))).toBe(true));
});
