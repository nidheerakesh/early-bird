type Child = Node | string | false | null | undefined;
type Props = Partial<Record<string, string | boolean | ((event: Event) => void)>>;

/** Builds an element. Text always goes in as text, never as markup. */
export function h<Tag extends keyof HTMLElementTagNameMap>(
  tag: Tag,
  props: Props = {},
  ...children: Child[]
): HTMLElementTagNameMap[Tag] {
  const el = document.createElement(tag);
  for (const [name, value] of Object.entries(props)) {
    if (typeof value === "function") el.addEventListener(name, value);
    else if (value === true) el.setAttribute(name, "");
    else if (typeof value === "string") el.setAttribute(name, value);
  }
  el.append(...children.filter((child): child is Node | string => !!child));
  return el;
}

export function field(
  label: string,
  control: HTMLInputElement | HTMLSelectElement,
  hint = "",
): HTMLElement {
  if (hint) control.setAttribute("aria-describedby", `${control.id}-hint`);
  return h(
    "div",
    { class: "field" },
    h("label", { for: control.id }, label),
    control,
    hint && h("p", { class: "muted", id: `${control.id}-hint` }, hint),
  );
}
