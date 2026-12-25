/**
 * Builds the extension.
 *
 *   node build.mjs        dist/ to load unpacked, and a zip in release/
 *   node build.mjs --dev  dist-dev/, which may also talk to a server on http://localhost
 *
 * The name comes from branding.json, the colours from desktop/src/styles.css and the icons from
 * the desktop app, so the extension follows them.
 */
import { execFileSync } from "node:child_process";
import { cpSync, mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { build as bundle } from "esbuild";

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, "..");
const read = (path) => readFileSync(path, "utf8");

/** The colours of one theme, for example { bg: "#fafaf8" }. */
export function colours(css, selector) {
  const at = css.indexOf(`${selector} {`);
  const block = at < 0 ? "" : css.slice(at, css.indexOf("}", at));
  const found = Object.fromEntries(
    [...block.matchAll(/--([\w-]+):\s*(#[0-9a-f]{3,8})/gi)].map(([, name, value]) => [name, value]),
  );
  for (const name of ["bg", "ink", "control", "accent", "danger", "warning"]) {
    if (!found[name]) throw new Error(`desktop/src/styles.css has no --${name} in ${selector}`);
  }
  return found;
}

const declare = (theme) =>
  Object.entries(theme)
    .map(([name, value]) => `--${name}: ${value};`)
    .join(" ");

export function manifest({ name, version, dev, hosts = [] }) {
  const local = dev ? ["http://localhost/*", "http://127.0.0.1/*"] : [];
  const connect = dev ? "https: http://localhost:* http://127.0.0.1:*" : "https:";
  return {
    manifest_version: 3,
    name: dev ? `${name} (development)` : name,
    version,
    description: "Fills application forms with your saved details. You check them and send them.",
    minimum_chrome_version: "120",
    permissions: ["activeTab", "scripting", "storage"],
    optional_host_permissions: ["https://*/*", ...local],
    ...(hosts.length > 0 ? { host_permissions: hosts } : {}),
    background: { service_worker: "background.js" },
    action: { default_title: name, default_popup: "popup.html" },
    icons: { 32: "icons/32.png", 64: "icons/64.png", 128: "icons/128.png" },
    content_security_policy: {
      extension_pages: `default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src ${connect}; base-uri 'none'; form-action 'none'; frame-ancestors 'none'`,
    },
  };
}

/** `hosts` is only for the end-to-end test, where nobody can answer Chrome's permission question. */
export async function buildExtension({ out, dev = false, hosts = [] }) {
  const { name } = JSON.parse(read(join(root, "branding.json")));
  const { version } = JSON.parse(read(join(here, "package.json")));
  const css = read(join(root, "desktop/src/styles.css"));
  const light = colours(css, ":root");
  const dark = colours(css, ':root[data-theme="dark"]');
  const src = join(here, "src");

  rmSync(out, { recursive: true, force: true });
  mkdirSync(join(out, "icons"), { recursive: true });
  await bundle({
    entryPoints: {
      background: join(src, "background/index.ts"),
      popup: join(src, "popup/popup.ts"),
      content: join(src, "content/index.ts"),
    },
    outdir: out,
    bundle: true,
    format: "iife",
    target: "chrome120",
    charset: "utf8",
    legalComments: "none",
    define: { __ALLOW_LOCAL_SERVER__: String(dev) },
  });
  const save = (file, text) => writeFileSync(join(out, file), text);
  save("manifest.json", `${JSON.stringify(manifest({ name, version, dev, hosts }), null, 2)}\n`);
  save("popup.html", read(join(src, "popup/popup.html")).replaceAll("%APP_NAME%", name));
  save(
    "popup.css",
    `:root { ${declare(light)} }\n@media (prefers-color-scheme: dark) { :root { ${declare(dark)} } }\n${read(join(src, "popup/popup.css"))}`,
  );
  save(
    "content.css",
    read(join(src, "content/content.css")).replace(/%([\w-]+)%/g, (_, colour) => {
      if (!light[colour]) throw new Error(`No colour called ${colour}`);
      return light[colour];
    }),
  );
  const icons = join(root, "desktop/src-tauri/icons");
  for (const size of [32, 64, 128]) {
    cpSync(join(icons, `${size}x${size}.png`), join(out, `icons/${size}.png`));
  }
  return { name, version };
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const dev = process.argv.includes("--dev");
  const out = join(here, dev ? "dist-dev" : "dist");
  const { name, version } = await buildExtension({ out, dev });
  console.log(`Built ${out}`);
  if (!dev) {
    const slug = name.toLowerCase().replace(/[^a-z0-9]+/g, "-");
    const release = join(here, "release");
    const zip = join(release, `${slug}-chrome-${version}.zip`);
    rmSync(release, { recursive: true, force: true });
    mkdirSync(release);
    execFileSync("zip", ["-q", "-r", "-X", zip, "."], { cwd: out });
    console.log(`Built ${zip}`);
  }
}
