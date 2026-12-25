/**
 * The only code that acts on a page. It can type into a field and press a choice. It refuses
 * anything that is, or sits inside, a button or a link, so it cannot send a form or move on to
 * its next page.
 */

const CHOICE =
  'input[type="radio"], input[type="checkbox"], [role="radio"], [role="checkbox"], ' +
  '[role="option"], [role="listbox"], [role="combobox"], .select__control, .select__option';

const NEVER =
  'button, a, summary, [role="button"], [role="link"], [type="submit"], [type="image"], ' +
  '[type="button"], [type="reset"]';

export function mayPress(el: Element): boolean {
  return el.matches(CHOICE) && el.closest(NEVER) === null;
}

export function press(el: HTMLElement): void {
  if (!mayPress(el)) throw new Error("Refused to press something that is not a choice");
  const init = { bubbles: true, cancelable: true, composed: true, button: 0 };
  el.dispatchEvent(new MouseEvent("mousedown", { ...init, buttons: 1 }));
  el.dispatchEvent(new MouseEvent("mouseup", init));
  el.click();
}

/**
 * The page does not have the keyboard while the popup is open, and Chrome then keeps focus events
 * back. Pages that check a field on leaving it, or open a list on entering it, still need them.
 */
export function enter(el: HTMLElement): void {
  let told = false;
  const listen = () => (told = true);
  el.addEventListener("focus", listen, { once: true });
  el.focus({ preventScroll: true });
  el.removeEventListener("focus", listen);
  if (told) return;
  el.dispatchEvent(new FocusEvent("focus", { composed: true }));
  el.dispatchEvent(new FocusEvent("focusin", { bubbles: true, composed: true }));
}

export function leave(el: HTMLElement): void {
  let told = false;
  const listen = () => (told = true);
  el.addEventListener("blur", listen, { once: true });
  el.blur();
  el.removeEventListener("blur", listen);
  if (told) return;
  el.dispatchEvent(new FocusEvent("blur", { composed: true }));
  el.dispatchEvent(new FocusEvent("focusout", { bubbles: true, composed: true }));
}

type Valued = HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement;

/** Frameworks replace `value` on the element itself, so the browser's own setter is used. */
export function setValue(el: Valued, value: string): void {
  const view = el.ownerDocument.defaultView ?? window;
  const proto =
    el instanceof view.HTMLTextAreaElement
      ? view.HTMLTextAreaElement.prototype
      : el instanceof view.HTMLSelectElement
        ? view.HTMLSelectElement.prototype
        : view.HTMLInputElement.prototype;
  Object.getOwnPropertyDescriptor(proto, "value")!.set!.call(el, value);
  announce(el);
}

export function announce(el: Element): void {
  el.dispatchEvent(new Event("input", { bubbles: true, composed: true }));
  el.dispatchEvent(new Event("change", { bubbles: true }));
}
