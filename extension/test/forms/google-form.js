// Keeps the hidden entry inputs in step with the drawn controls, as Google's page does.
(() => {
  window.pressed = [];
  const entry = (el, value) => {
    const holder = el.closest("[data-entry]");
    if (holder) document.querySelector(`input[name="${holder.dataset.entry}"]`).value = value;
  };
  document.addEventListener("input", (event) => entry(event.target, event.target.value));
  document.addEventListener("click", (event) => {
    const el = event.target.closest("[role]");
    if (!el) return;
    const role = el.getAttribute("role");
    if (role === "button") window.pressed.push(el.id);
    if (role === "radio") {
      for (const other of el.closest("[role=radiogroup]").querySelectorAll("[role=radio]")) {
        other.setAttribute("aria-checked", String(other === el));
      }
      entry(el, el.dataset.value);
    }
    if (role === "checkbox") {
      el.setAttribute("aria-checked", String(el.getAttribute("aria-checked") !== "true"));
    }
    if (role === "listbox") {
      const open = el.getAttribute("aria-expanded") !== "true";
      el.setAttribute("aria-expanded", String(open));
      // As on Google's page: what opens is a copy of the options, and it stays afterwards.
      const [shown, copy] = el.children;
      if (open && !copy.hasChildNodes()) {
        for (const option of shown.children) copy.append(option.cloneNode(true));
      }
      copy.style.display = open ? "" : "none";
    }
    if (role === "option") {
      const list = el.closest("[role=listbox]");
      const [shown, copy] = list.children;
      for (const other of shown.children) {
        other.setAttribute("aria-selected", String(other.dataset.value === el.dataset.value));
      }
      copy.style.display = "none";
      list.setAttribute("aria-expanded", "false");
      entry(el, el.dataset.value);
    }
  });
})();
