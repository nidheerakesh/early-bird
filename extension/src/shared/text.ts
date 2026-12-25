/** Text comparison. Everything read from a page goes through `clean` before it is used or shown. */

export function clean(text: string | null | undefined, limit = 500): string {
  return (text ?? "").replace(/\s+/g, " ").trim().slice(0, limit);
}

/** A label without the marks that only say whether it is required. */
export function cleanLabel(text: string | null | undefined): string {
  return clean(
    clean(text, 2000)
      .replace(/[*✱＊]/g, " ")
      .replace(/\((required|optional)\)/gi, " ")
      .replace(/[\s:]+$/, ""),
  );
}

export function isMarkedRequired(text: string | null | undefined): boolean {
  return /[*✱＊]\s*$|^\s*[*✱＊]|\(required\)/i.test(clean(text, 2000));
}

/** Lower case words separated by single spaces. Letters of any script are kept. */
export function normalise(text: string): string {
  return text
    .normalize("NFKC")
    .toLowerCase()
    .replace(/[’']/g, "")
    .replace(/[^\p{L}\p{M}\p{N}+#]+/gu, " ")
    .trim();
}

export function sameText(a: string, b: string): boolean {
  const left = normalise(a);
  return left !== "" && left === normalise(b);
}

/** Is this one of a list's "Choose…" entries rather than an answer? */
export function isPlaceholderOption(text: string): boolean {
  const words = normalise(text);
  return words === "" || /^(please )?(select|choose|pick)\b/.test(words);
}

/**
 * The one option that says the same as `value`, or -1. Dialling codes and short codes after a
 * name are ignored, so "India" finds "India (+91)". Two equal options mean no answer.
 */
export function findOption(options: readonly string[], value: string): number {
  const exact = options.flatMap((option, i) => (sameText(option, value) ? [i] : []));
  if (exact.length > 0) return exact.length === 1 ? exact[0]! : -1;
  const bare = (text: string) =>
    text.replace(/\s*\(?\+\d[\d\s-]*\)?\s*$/, "").replace(/\s*\([A-Z]{2,3}\)\s*$/, "");
  const loose = options.flatMap((option, i) =>
    !isPlaceholderOption(option) && sameText(bare(option), value) ? [i] : [],
  );
  return loose.length === 1 ? loose[0]! : -1;
}
