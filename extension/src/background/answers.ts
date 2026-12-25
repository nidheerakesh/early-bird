/** Finds the user's own saved answer to a question. */
import { normalise } from "../shared/text";
import type { Profile } from "../shared/types";

type SavedAnswer = Profile["answers"][number];

export type AnswerMatch =
  | { kind: "exact" | "near"; answer: string; question: string }
  /** Alike, but about something else: worth a mention, never filled. */
  | { kind: "similar"; question: string }
  | { kind: "none" };

/** Words that can come or go without changing what is asked. */
const FILLER = new Set(
  (
    "a an the please kindly briefly your you do to of for in on at is are be us our this that and " +
    "me tell describe explain so here below above any"
  ).split(" "),
);

function oneEditApart(a: string, b: string): boolean {
  if (Math.abs(a.length - b.length) > 1) return false;
  let i = 0;
  while (i < a.length && a[i] === b[i]) i++;
  if (a.length === b.length) return a.slice(i + 1) === b.slice(i + 1);
  return a.length > b.length ? a.slice(i + 1) === b.slice(i) : a.slice(i) === b.slice(i + 1);
}

/** Forms of one word, or a typing slip. Short words and numbers must be the same. */
function sameWord(a: string, b: string): boolean {
  if (a === b) return true;
  if (a.length < 5 || b.length < 5 || a[0] !== b[0] || /\d/.test(a + b)) return false;
  return oneEditApart(a, b);
}

/**
 * Near means every word that carries meaning has its partner, in the same order. "Why do you want
 * to work at Acme?" and the same about Globex differ in the word that matters most, so a share of
 * equal words is not enough.
 */
function nearlySame(a: string[], b: string[]): boolean {
  const left = a.filter((word) => !FILLER.has(word));
  const right = b.filter((word) => !FILLER.has(word));
  return (
    left.length >= 2 &&
    left.length === right.length &&
    left.every((word, i) => sameWord(word, right[i]!))
  );
}

function overlap(a: string[], b: string[]): number {
  const rest = [...b];
  let shared = 0;
  for (const word of a) {
    const at = rest.indexOf(word);
    if (at >= 0) {
      rest.splice(at, 1);
      shared++;
    }
  }
  return (2 * shared) / (a.length + b.length || 1);
}

export function findAnswer(label: string, saved: readonly SavedAnswer[]): AnswerMatch {
  const asked = normalise(label);
  if (!asked) return { kind: "none" };
  const usable = saved.filter((item) => item.answer.trim() && normalise(item.question));

  const pick = (kind: "exact" | "near", found: SavedAnswer[]): AnswerMatch | null => {
    if (found.length === 0) return null;
    const answers = new Set(found.map((item) => item.answer.trim()));
    // Two different answers to the same question: the user has to say which.
    if (answers.size > 1) return { kind: "similar", question: found[0]!.question };
    return { kind, answer: found[0]!.answer.trim(), question: found[0]!.question };
  };

  const words = asked.split(" ");
  const exact = pick(
    "exact",
    usable.filter((item) => normalise(item.question) === asked),
  );
  if (exact) return exact;
  const near = pick(
    "near",
    usable.filter((item) => nearlySame(words, normalise(item.question).split(" "))),
  );
  if (near) return near;
  if (words.length < 3) return { kind: "none" };
  const similar = usable
    .map((item) => ({ item, share: overlap(words, normalise(item.question).split(" ")) }))
    .filter(({ share }) => share >= 0.7)
    .sort((a, b) => b.share - a.share)[0];
  return similar ? { kind: "similar", question: similar.item.question } : { kind: "none" };
}
