import { clean, cleanLabel, isMarkedRequired } from "../../shared/text";
import { fromTitle } from "../../shared/page-title";
import type { Field, FieldKind } from "../../shared/types";
import { isTrap, isVisible, textByIds, textOf } from "../dom";
import type { Question } from "../questions";

/**
 * Google draws every question itself, and its class names change. Only roles are used here: a
 * list item with a heading is a question, and the controls inside it have the roles of what they
 * look like. The hidden entry.123 inputs are Google's own and are left to it.
 */
export function googleQuestions(doc: Document): Question[] {
  const found: Question[] = [];
  for (const item of doc.querySelectorAll<HTMLElement>("form [role=listitem]")) {
    if (item.parentElement?.closest("[role=listitem]") || !isVisible(item)) continue;
    const heading = item.querySelector("[role=heading]");
    if (heading) found.push(...inItem(item, heading));
  }
  return found.filter(({ field }) => !isTrap(field.name, field.label));
}

function inItem(item: HTMLElement, heading: Element): Question[] {
  const title = textOf(heading);
  const required =
    isMarkedRequired(title) || !!item.querySelector("[required], [aria-required=true]");
  const make = (
    control: HTMLElement,
    kind: FieldKind,
    more: { label?: string; choices?: HTMLElement[]; options?: string[]; answered: boolean },
  ): Question => {
    const field: Omit<Field, "key" | "state"> = {
      kind,
      label: cleanLabel(more.label ?? title),
      section: "",
      inputType: control instanceof HTMLInputElement ? control.type : "",
      name: "",
      id: "",
      autocomplete: "",
      accept: "",
      options: (more.options ?? []).map((option) => clean(option, 200)),
      required,
    };
    return { field, control, choices: more.choices ?? [], block: item, answered: more.answered };
  };
  const name = (el: HTMLElement) =>
    clean(
      el.getAttribute("data-value") ??
        el.getAttribute("data-answer-value") ??
        el.getAttribute("aria-label") ??
        textOf(el),
      200,
    );
  const isOther = (el: HTMLElement) => name(el) === "__other_option__";

  const groups = [...item.querySelectorAll<HTMLElement>("[role=radiogroup]")].filter(isVisible);
  if (groups.length > 0) {
    return groups.map((group) => {
      const choices = [...group.querySelectorAll<HTMLElement>("[role=radio]")].filter(
        (el) => !isOther(el),
      );
      const row = clean(group.getAttribute("aria-label") ?? "");
      return make(group, "radio", {
        // In a grid, every row is a question of its own.
        label: groups.length > 1 ? `${title} ${row}` : title,
        choices,
        options: choices.map(name),
        answered: !!group.querySelector("[role=radio][aria-checked=true]"),
      });
    });
  }

  const boxes = [...item.querySelectorAll<HTMLElement>("[role=checkbox]")].filter(isVisible);
  if (boxes.length > 0) {
    const choices = boxes.filter((el) => !isOther(el));
    const options = choices.map(name);
    return [
      make(boxes[0]!, boxes.length === 1 ? "tick" : "checkboxes", {
        label: boxes.length === 1 ? `${title} ${options[0] ?? ""}` : title,
        choices,
        options,
        answered: boxes.some((el) => el.getAttribute("aria-checked") === "true"),
      }),
    ];
  }

  const list = item.querySelector<HTMLElement>("[role=listbox]");
  if (list) {
    const all = [...list.querySelectorAll<HTMLElement>("[role=option]")].filter(
      (el) => el.getAttribute("data-value") !== "",
    );
    // A list that has been opened holds every option twice.
    const choices = all.filter((el, i) => all.findIndex((other) => name(other) === name(el)) === i);
    return [
      make(list, "combobox", {
        options: choices.map(name),
        answered: choices.some((el) => el.getAttribute("aria-selected") === "true"),
      }),
    ];
  }

  const inputs = [
    ...item.querySelectorAll<HTMLInputElement | HTMLTextAreaElement>(
      "input:not([type=hidden]), textarea",
    ),
  ].filter((el) => isVisible(el) && !el.disabled && !el.readOnly);
  if (inputs.length > 0) {
    return inputs.map((el) => {
      const own = textByIds(doc(el), el.getAttribute("aria-labelledby"));
      const part = clean(el.getAttribute("aria-label") ?? "");
      return make(el, el instanceof HTMLTextAreaElement ? "textarea" : "text", {
        // Dates and times have several boxes, and only the label of each tells them apart.
        label: inputs.length > 1 ? `${title} ${part || own}` : title,
        answered: el.value.trim() !== "",
      });
    });
  }

  const upload = item.querySelector<HTMLElement>("[role=button]");
  return upload ? [make(upload, "file-button", { answered: false })] : [];
}

function doc(el: Element): Document {
  return el.ownerDocument;
}

export function googleHeading(page: Document): { organisation: string; role: string } {
  return fromTitle("google-forms", page.title);
}
