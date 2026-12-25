/** Reading the page. Text only: nothing from a page is ever treated as markup. */
import { clean } from "../shared/text";

const NOT_LABEL_TEXT =
  "input, select, textarea, button, script, style, svg, noscript, [role=listbox], [role=option], [data-form-help]";

/** The text a person reads as an element's label, without the text of controls inside it. */
export function textOf(node: Element | null): string {
  if (!node) return "";
  let text = "";
  const walk = (current: Node) => {
    if (current.nodeType === Node.TEXT_NODE) text += current.nodeValue ?? "";
    if (!(current instanceof Element) || (current !== node && current.matches(NOT_LABEL_TEXT))) {
      return;
    }
    for (const child of current.childNodes) walk(child);
    // Words in neighbouring blocks would otherwise run together.
    text += " ";
  };
  walk(node);
  return clean(text, 2000);
}

export function textByIds(doc: Document, ids: string | null): string {
  return clean(
    (ids ?? "")
      .split(/\s+/)
      .filter(Boolean)
      .map((id) => textOf(doc.getElementById(id)))
      .join(" "),
    2000,
  );
}

/** jsdom and pages in a hidden frame have no layout, so sizes say nothing there. */
function hasLayout(doc: Document): boolean {
  return doc.documentElement.getBoundingClientRect().width > 0;
}

/**
 * Can a person see this? Fields that only software would find are traps for bots, and filling
 * one can get an application thrown away.
 */
export function isVisible(el: Element): boolean {
  const view = el.ownerDocument.defaultView;
  if (!view || !el.isConnected) return false;
  // Inherited, but a child can turn it back on, so only the element's own value counts.
  if (view.getComputedStyle(el).visibility === "hidden") return false;
  for (let node: Element | null = el; node; node = node.parentElement) {
    const style = view.getComputedStyle(node);
    if (style.display === "none" || style.opacity === "0") return false;
    if (/^-\d{3,}/.test(style.left) || /^-\d{3,}/.test(style.top)) return false;
    if (node.getAttribute("aria-hidden") === "true" || node.hasAttribute("hidden")) return false;
    if (/^inset\((50|100)%/.test(style.clipPath) || /^rect\(0(px)?,? 0/.test(style.clip)) {
      return false;
    }
  }
  if (!hasLayout(el.ownerDocument)) return true;
  const box = el.getBoundingClientRect();
  return (
    box.width > 2 &&
    box.height > 2 &&
    box.right + view.scrollX > 0 &&
    box.bottom + view.scrollY > 0
  );
}

const TRAP = /honey ?pot|\bbot ?(field|check|trap)\b|\bhp\b|\b(leave|keep) (this |it )?(field )?(blank|empty)\b|\bif you are (a )?human\b/;

export function isTrap(names: string, label: string): boolean {
  return TRAP.test(names.toLowerCase().replace(/[_\-[\]]+/g, " ")) || TRAP.test(label.toLowerCase());
}

export function wait(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

export async function until(test: () => boolean, ms: number): Promise<boolean> {
  const end = Date.now() + ms;
  while (!test()) {
    if (Date.now() >= end) return false;
    await wait(40);
  }
  return true;
}
