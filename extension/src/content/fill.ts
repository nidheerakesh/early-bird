/** Carries out the steps for one question at a time, and checks that each one took hold. */
import { clean, findOption, normalise, sameText } from "../shared/text";
import type { FilePayload } from "../shared/types";
import { announce, enter, leave, press, setValue } from "./act";
import { isVisible, textOf, until, wait } from "./dom";
import type { Question } from "./questions";

export type Outcome = { ok: true } | { ok: false; note: string };

const REFUSED: Outcome = { ok: false, note: "The page did not accept the saved answer." };

type Valued = HTMLInputElement | HTMLTextAreaElement;

function fillText(el: Valued, value: string): Outcome {
  const text = el instanceof HTMLInputElement ? value.replace(/\s*\n\s*/g, " ") : value;
  if (el.maxLength > 0 && text.length > el.maxLength) {
    return {
      ok: false,
      note: `Your saved answer is longer than the ${el.maxLength} characters allowed here.`,
    };
  }
  const before = el.value;
  enter(el);
  setValue(el, text);
  leave(el);
  if (sameValue(el.value, text)) return { ok: true };
  setValue(el, before);
  return REFUSED;
}

/** Pages often put spaces or brackets into a phone number. That is still the same answer. */
function sameValue(now: string, wanted: string): boolean {
  const bare = (text: string) => text.replace(/[\s()-]/g, "").toLowerCase();
  return bare(now) === bare(wanted) || bare(now).endsWith(bare(wanted));
}

function fillSelect(el: HTMLSelectElement, value: string): Outcome {
  const at = findOption([...el.options].map((option) => option.textContent ?? ""), value);
  if (at < 0) return REFUSED;
  setValue(el, el.options[at]!.value);
  return el.selectedIndex === at ? { ok: true } : REFUSED;
}

function isOn(el: HTMLElement): boolean {
  if (el instanceof HTMLInputElement) return el.checked;
  return el.getAttribute("aria-checked") === "true" || el.getAttribute("aria-selected") === "true";
}

async function fillChoices(question: Question, values: string[]): Promise<Outcome> {
  for (const value of values) {
    const el = question.choices[question.field.options.indexOf(value)];
    if (!el) return REFUSED;
    if (!isOn(el)) press(el);
    if (!(await until(() => isOn(el), 500))) return REFUSED;
  }
  return { ok: true };
}

function pickYourself(value: string): Outcome {
  return { ok: false, note: `Choose it from the list. You saved “${clean(value, 80)}”.` };
}

function openOptions(control: HTMLElement): HTMLElement[] {
  const doc = control.ownerDocument;
  const id = control.getAttribute("aria-controls") ?? control.getAttribute("aria-owns");
  const list =
    (id && doc.getElementById(id)) ||
    control.closest(".select__container, .select-shell")?.querySelector("[role=listbox]") ||
    (control.getAttribute("role") === "listbox" ? control : null);
  return [...(list?.querySelectorAll<HTMLElement>("[role=option]") ?? [])].filter(isVisible);
}

async function fillCombobox(question: Question, value: string): Promise<Outcome> {
  const { control } = question;
  const box = control.closest<HTMLElement>(".select__control") ?? control;
  const isList = ["combobox", "listbox"].includes(control.getAttribute("role") ?? "");
  if (!isList) return pickYourself(value);

  // Google lists the options before it opens, so a missing one needs no opening.
  if (question.choices.length > 0 && findOption(question.field.options, value) < 0) {
    return pickYourself(value);
  }
  // Google shows a copy of its options while the list is open, and keeps the answer in the first.
  const holds = (wanted: string) =>
    [box, control.parentElement].some(
      (el) =>
        !!el &&
        [...el.querySelectorAll(".select__single-value")].some((chosen) =>
          sameText(textOf(chosen), wanted),
        ),
    ) ||
    [...control.querySelectorAll<HTMLElement>("[role=option]")].some(
      (el) => isOn(el) && sameText(textOf(el), wanted),
    ) ||
    ("value" in control && normalise(String(control.value)) === normalise(wanted));
  if (holds(value)) return { ok: true };
  press(box);
  if (control !== box) enter(control);
  await until(() => openOptions(control).length > 0, 800);
  const options = openOptions(control);
  const at = findOption(
    options.map((el) => el.getAttribute("data-value") || textOf(el)),
    value,
  );
  const option = options[at];
  if (!option) {
    if (control.getAttribute("role") === "listbox") press(box);
    leave(control);
    return pickYourself(value);
  }
  const wanted = textOf(option);
  press(option);
  const took = await until(() => holds(wanted), 800);
  leave(control);
  return took ? { ok: true } : pickYourself(value);
}

export async function fillQuestion(question: Question, values: string[]): Promise<Outcome> {
  const { control, field } = question;
  const [value] = values;
  if (value === undefined) return REFUSED;
  switch (field.kind) {
    case "text":
    case "textarea":
      return fillText(control as Valued, value);
    case "select":
      return fillSelect(control as HTMLSelectElement, value);
    case "radio":
    case "checkboxes":
      return fillChoices(question, values);
    case "combobox":
      return fillCombobox(question, value);
    default:
      return REFUSED;
  }
}

/** What the question holds now, to notice later changes. */
export function snapshot(question: Question): string {
  const { control, choices, block } = question;
  if (choices.length > 0) return choices.map(isOn).join();
  if (question.field.kind === "combobox") {
    return clean(
      [...(control.closest(".select__control") ?? block).querySelectorAll(".select__single-value")]
        .map(textOf)
        .join(" ") + ("value" in control ? String(control.value) : ""),
    );
  }
  return "value" in control ? String(control.value) : "";
}

function toFile(payload: FilePayload): File {
  const bytes = Uint8Array.from(atob(payload.base64), (char) => char.charCodeAt(0));
  return new File([bytes], payload.filename, { type: payload.contentType });
}

export function accepts(accept: string, filename: string, contentType: string): boolean {
  const rules = accept.toLowerCase().split(",").map((rule) => rule.trim()).filter(Boolean);
  return (
    rules.length === 0 ||
    rules.some(
      (rule) =>
        rule === "*/*" ||
        rule === contentType.toLowerCase() ||
        (rule.startsWith(".") && filename.toLowerCase().endsWith(rule)) ||
        (rule.endsWith("/*") && contentType.toLowerCase().startsWith(rule.slice(0, -1))),
    )
  );
}

function errorText(block: Element): string {
  return [...block.querySelectorAll("[role=alert], .error, .field-error, .resume-upload-failure")]
    .filter(isVisible)
    .map(textOf)
    .join(" ")
    .trim();
}

export function showsFile(block: Element, filename: string): boolean {
  return block.isConnected && textOf(block).includes(filename);
}

/** Puts the file into the page's own file input, then waits to see whether the page kept it. */
export async function attachFile(question: Question, payload: FilePayload): Promise<boolean> {
  const input = question.control;
  if (!(input instanceof HTMLInputElement) || input.type !== "file" || input.disabled) return false;
  if (!accepts(input.accept, payload.filename, payload.contentType)) return false;
  const errorBefore = errorText(question.block);
  try {
    const transfer = new DataTransfer();
    transfer.items.add(toFile(payload));
    input.files = transfer.files;
    announce(input);
  } catch {
    return false;
  }
  const inInput = () => input.isConnected && input.files?.[0]?.name === payload.filename;
  const kept = () => inInput() || showsFile(question.block, payload.filename);
  // Some pages upload at once and empty the input, others drop a file they do not like.
  await wait(600);
  await until(kept, 4000);
  return kept() && errorText(question.block) === errorBefore;
}
