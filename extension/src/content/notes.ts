/** Marks on the page that say, in words as well as colour, what still needs the user. */
import type { Status } from "../shared/types";

const TITLES: Partial<Record<Status, string>> = {
  look: "Check this",
  missing: "Missing",
  optional: "Optional, left empty",
  yours: "For you to answer",
};

interface Mark {
  note: HTMLElement;
  block: HTMLElement;
  control: HTMLElement;
  stop: () => void;
}

const marks = new Set<Mark>();
let count = 0;

function describedBy(el: Element): string[] {
  return (el.getAttribute("aria-describedby") ?? "").split(/\s+/).filter(Boolean);
}

function remove(mark: Mark): void {
  marks.delete(mark);
  mark.stop();
  mark.note.remove();
  mark.block.removeAttribute("data-form-help-block");
  const rest = describedBy(mark.control).filter((id) => id !== mark.note.id);
  if (rest.length > 0) mark.control.setAttribute("aria-describedby", rest.join(" "));
  else mark.control.removeAttribute("aria-describedby");
}

export function clearNotes(): void {
  for (const mark of [...marks]) remove(mark);
}

export function addNote(
  block: HTMLElement,
  control: HTMLElement,
  status: Status,
  text: string,
): void {
  const title = TITLES[status];
  if (!title) return;
  const doc = block.ownerDocument;
  const note = doc.createElement("div");
  note.id = `form-help-note-${++count}`;
  note.setAttribute("data-form-help", status);
  const strong = doc.createElement("strong");
  strong.textContent = title;
  note.append(strong, text ? `: ${text}` : "");
  block.append(note);
  block.setAttribute("data-form-help-block", status);
  control.setAttribute("aria-describedby", [...describedBy(control), note.id].join(" "));

  // Gone as soon as the user deals with it. Events made by scripts do not count.
  const done = (event: Event) => {
    if (event.isTrusted && !note.contains(event.target as Node)) remove(mark);
  };
  // Choices that the page draws itself send no input event.
  const picked = (event: Event) => {
    const { target } = event;
    if (target instanceof Element && target.closest("[role=radio], [role=checkbox], [role=option]")) {
      done(event);
    }
  };
  block.addEventListener("click", picked);
  block.addEventListener("input", done);
  block.addEventListener("change", done);
  const mark: Mark = {
    note,
    block,
    control,
    stop: () => {
      block.removeEventListener("click", picked);
      block.removeEventListener("input", done);
      block.removeEventListener("change", done);
    },
  };
  marks.add(mark);
}
