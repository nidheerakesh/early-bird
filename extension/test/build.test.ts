import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterAll, beforeAll, expect, it } from "vitest";
import branding from "../../branding.json";
import { buildExtension, colours } from "../build.mjs";

const out = mkdtempSync(join(tmpdir(), "extension-"));
const read = (file: string) => readFileSync(join(out, file), "utf8");
beforeAll(() => buildExtension({ out }));
afterAll(() => rmSync(out, { recursive: true, force: true }));

it("takes its name from branding.json", () => {
  const made = JSON.parse(read("manifest.json"));
  expect(made.name).toBe(branding.name);
  expect(read("popup.html")).toContain(`<title>${branding.name}</title>`);
  expect(read("popup.js")).toContain(branding.name);
});

it("asks for no more than it needs", () => {
  const made = JSON.parse(read("manifest.json"));
  expect(made.permissions).toEqual(["activeTab", "scripting", "storage"]);
  expect(made.optional_host_permissions).toEqual(["https://*/*"]);
  expect(made.host_permissions).toBeUndefined();
  expect(made.content_scripts).toBeUndefined();
  expect(made.externally_connectable).toBeUndefined();
  expect(made.web_accessible_resources).toBeUndefined();
  expect(made.content_security_policy.extension_pages).toContain("script-src 'self';");
  expect(JSON.stringify(made)).not.toContain("http://");
});

it("uses the desktop app's colours", () => {
  const css = readFileSync(join(import.meta.dirname, "../../desktop/src/styles.css"), "utf8");
  const light = colours(css, ":root");
  const dark = colours(css, ':root[data-theme="dark"]');
  expect(read("popup.css")).toContain(`--accent: ${light["accent"]};`);
  expect(read("popup.css")).toContain(`--accent: ${dark["accent"]};`);
  expect(read("content.css")).toContain(light["danger"]);
  expect(read("content.css")).not.toMatch(/%[\w-]+%/);
});
