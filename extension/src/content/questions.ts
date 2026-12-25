/** Finds the questions on a form. Each platform says where its form is and how it labels things. */
import { cleanLabel, isMarkedRequired, isPlaceholderOption, clean } from "../shared/text";
import type { Field, FieldKind } from "../shared/types";
import { isTrap, isVisible, textByIds, textOf } from "./dom";

export interface Question {
  field: Omit<Field, "key" | "state">;
  /** What is typed into, chosen from or opened. */
  control: HTMLElement;
  /** The choices of a radio or checkbox question, in the order of `field.options`. */
  choices: HTMLElement[];
  /** The block that holds the whole question. Notes go at its end. */
  block: HTMLElement;
  answered: boolean;
}

export interface PlatformReader {
  /** The part of the page that holds the application form. */
  root(doc: Document): ParentNode | null;
  /** Selector for the block around one question. */
  blocks: string;
  /** Selectors, inside a block, for the question's text. The first that finds one is used. */
  blockLabels: string[];
  /** The block's label is cleaner than the field's own, which wraps buttons and messages too. */
  blockFirst?: boolean;
  heading(doc: Document): { organisation: string; role: string };
  /** Controls that need the user to pick from a list the page fetches. */
  needsPicking?(el: Element): boolean;
}

type Input = HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement;

const SKIPPED_TYPES = new Set(["hidden", "submit", "button", "image", "reset", "search", "color", "range"]);

function blockOf(el: Element, reader: PlatformReader): HTMLElement {
  const block = el.closest<HTMLElement>(reader.blocks) ?? el.closest("label") ?? el;
  // A note inside a label would become part of the field's name.
  const label = block.closest("label");
  return ((label ?? (block === el ? el : null))?.parentElement ?? block) as HTMLElement;
}

function ownLabel(el: Input): string {
  const doc = el.ownerDocument;
  return (
    textByIds(doc, el.getAttribute("aria-labelledby")) ||
    clean([...(el.labels ?? [])].map(textOf).join(" "), 2000) ||
    clean(el.getAttribute("aria-label"), 2000)
  );
}

function blockLabel(el: Element, reader: PlatformReader): string {
  const block = el.closest(reader.blocks);
  for (const selector of block ? reader.blockLabels : []) {
    const text = textOf(block!.querySelector(selector));
    if (text) return text;
  }
  return "";
}

function labelOf(el: Input, reader: PlatformReader): string {
  return reader.blockFirst
    ? blockLabel(el, reader) || ownLabel(el)
    : ownLabel(el) || blockLabel(el, reader);
}

function sectionOf(el: Element): string {
  const parts: string[] = [];
  for (
    let node = el.parentElement;
    node && node.tagName !== "FORM" && node.tagName !== "BODY";
    node = node.parentElement
  ) {
    if (/eeoc?\b|demographic|self.?identif/i.test(`${node.id} ${node.className}`)) {
      parts.push("Demographic questions");
    }
    const first = node.querySelector(":scope > h2, :scope > h3, :scope > h4, :scope > legend");
    if (first) parts.push(textOf(first));
  }
  return clean(parts.join(" "), 300);
}

function describe(
  el: Element,
  kind: FieldKind,
  rawLabel: string,
  more: { options?: string[]; required?: boolean } = {},
): Question["field"] {
  const input = el as HTMLInputElement;
  return {
    kind,
    label: cleanLabel(rawLabel),
    section: sectionOf(el),
    inputType: el.tagName === "INPUT" ? input.type : "",
    name: clean(el.getAttribute("name"), 200),
    id: clean(el.id, 200),
    autocomplete: clean(el.getAttribute("autocomplete"), 100),
    accept: clean(el.getAttribute("accept"), 200),
    options: (more.options ?? []).slice(0, 400).map((option) => clean(option, 200)),
    required:
      more.required ??
      (input.required === true ||
        el.getAttribute("aria-required") === "true" ||
        isMarkedRequired(rawLabel)),
  };
}

function choiceQuestion(group: HTMLInputElement[], reader: PlatformReader): Question {
  const first = group[0]!;
  // A fieldset around several questions says nothing about this one.
  const around = first.closest("fieldset");
  const fieldset =
    around &&
    [...around.querySelectorAll("input:not([type=hidden]), select, textarea")].every((el) =>
      (group as Element[]).includes(el),
    )
      ? around
      : null;
  const label =
    textOf(fieldset?.querySelector("legend") ?? null) ||
    textByIds(first.ownerDocument, fieldset?.getAttribute("aria-labelledby") ?? null) ||
    textByIds(
      first.ownerDocument,
      first.closest("[role=radiogroup], [role=group]")?.getAttribute("aria-labelledby") ?? null,
    ) ||
    blockLabel(first, reader);
  const options = group.map((el) => ownLabel(el) || el.value);
  const alone = first.type === "checkbox" && group.length === 1;
  const tickLabel = label.includes(options[0]!) ? label : clean(`${label} ${options[0]}`, 2000);
  return {
    field: describe(
      first,
      alone ? "tick" : first.type === "radio" ? "radio" : "checkboxes",
      alone ? tickLabel : label,
      {
        options,
        required: group.some((el) => el.required) || isMarkedRequired(label) || undefined,
      },
    ),
    control: first,
    choices: group,
    block: fieldset ?? blockOf(first, reader),
    answered: group.some((el) => el.checked),
  };
}

function choiceSeen(el: HTMLInputElement): boolean {
  return isVisible(el) || [...(el.labels ?? [])].some(isVisible);
}

/** Lists drawn by the page: an input or box with the combobox role inside some control. */
function comboboxQuestion(el: HTMLElement, reader: PlatformReader): Question {
  const box = el.closest<HTMLElement>(".select__control") ?? el;
  const label = labelOf(el as Input, reader);
  return {
    field: describe(el, "combobox", label),
    control: el,
    choices: [],
    block: blockOf(box, reader),
    answered:
      !!box.querySelector(".select__single-value, .select__multi-value") ||
      ("value" in el && (el as HTMLInputElement).value !== ""),
  };
}

function fileQuestion(el: HTMLInputElement, reader: PlatformReader): Question | null {
  // File inputs are usually hidden behind a button, so the block decides whether it is shown.
  const block = blockOf(el, reader);
  if (!isVisible(block)) return null;
  const group = el.closest('[role="group"][aria-labelledby]');
  const label =
    textByIds(el.ownerDocument, group?.getAttribute("aria-labelledby") ?? null) ||
    blockLabel(el, reader) ||
    ownLabel(el);
  return {
    field: describe(el, "file", label),
    control: el,
    choices: [],
    block,
    answered: (el.files?.length ?? 0) > 0,
  };
}

function selectQuestion(el: HTMLSelectElement, reader: PlatformReader): Question | null {
  // Older Greenhouse pages hide the real list and draw their own over it.
  const drawn = el.parentElement?.querySelector(".select2-container") ?? null;
  if (!isVisible(el) && !(drawn && isVisible(drawn))) return null;
  const options = [...el.options].map((option) => clean(option.textContent, 200));
  const chosen = el.options[el.selectedIndex];
  return {
    field: describe(el, "select", labelOf(el, reader), { options }),
    control: el,
    choices: [],
    block: blockOf(el, reader),
    answered: !!chosen && chosen.value !== "" && !isPlaceholderOption(chosen.textContent ?? ""),
  };
}

export function htmlQuestions(root: ParentNode, reader: PlatformReader): Question[] {
  const found: Question[] = [];
  const groups = new Set<string>();
  const controls = root.querySelectorAll<HTMLElement>("input, textarea, select, [role=combobox]");
  for (const el of controls) {
    if (el.matches(":disabled, [readonly]")) continue;
    let question: Question | null = null;
    if (el.getAttribute("role") === "combobox" || reader.needsPicking?.(el)) {
      if (isVisible(el.closest(".select__control") ?? el)) question = comboboxQuestion(el, reader);
    } else if (el instanceof HTMLSelectElement) {
      question = selectQuestion(el, reader);
    } else if (el instanceof HTMLTextAreaElement) {
      if (isVisible(el)) question = textQuestion(el, "textarea", reader);
    } else if (el instanceof HTMLInputElement) {
      if (SKIPPED_TYPES.has(el.type)) continue;
      if (el.type === "file") question = fileQuestion(el, reader);
      else if (el.type === "radio" || el.type === "checkbox") {
        const id = `${el.type} ${el.name || el.id}`;
        if (groups.has(id)) continue;
        groups.add(id);
        const group = el.name
          ? [...controls].filter(
              (other): other is HTMLInputElement =>
                other instanceof HTMLInputElement &&
                other.type === el.type &&
                other.name === el.name &&
                !other.disabled &&
                choiceSeen(other),
            )
          : [el].filter(choiceSeen);
        if (group.length > 0) question = choiceQuestion(group, reader);
      } else if (isVisible(el)) question = textQuestion(el, "text", reader);
    }
    if (question && !isTrap(`${question.field.name} ${question.field.id}`, question.field.label)) {
      found.push(question);
    }
  }
  return found;
}

function textQuestion(
  el: HTMLInputElement | HTMLTextAreaElement,
  kind: "text" | "textarea",
  reader: PlatformReader,
): Question {
  const label = labelOf(el, reader) || clean(el.placeholder);
  return {
    field: describe(el, kind, label),
    control: el,
    choices: [],
    block: blockOf(el, reader),
    answered: el.value.trim() !== "",
  };
}

/** The form with the most fields that also asks for an email address or a file. */
export function likeliestForm(doc: Document): HTMLFormElement | null {
  const size = (form: HTMLFormElement) =>
    form.querySelectorAll("input:not([type=hidden]), textarea, select").length;
  return (
    [...doc.forms]
      .filter((form) => size(form) >= 3 && form.querySelector("input[type=file], input[type=email], input[name*=email]"))
      .sort((a, b) => size(b) - size(a))[0] ?? null
  );
}
