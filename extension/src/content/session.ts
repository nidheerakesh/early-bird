/** One page's state between clicks. The background calls these through chrome.scripting. */
import { platformOf, type Platform } from "../shared/sites";
import type { Field, FieldResult, FilePayload, Scan, Step } from "../shared/types";
import { attachFile, fillQuestion, showsFile, snapshot } from "./fill";
import { addNote, clearNotes } from "./notes";
import { googleHeading, googleQuestions } from "./platforms/google-forms";
import { greenhouse } from "./platforms/greenhouse";
import { lever } from "./platforms/lever";
import { htmlQuestions, type PlatformReader, type Question } from "./questions";

const READERS: Record<Exclude<Platform, "google-forms">, PlatformReader> = { greenhouse, lever };

export class PageSession {
  private questions = new Map<string, Question>();
  /** What each question held when the page was read. */
  private seen = new Map<string, string>();
  /** What an earlier click left in each control. */
  private filled = new WeakMap<HTMLElement, string>();
  private attached: { block: Element; filename: string } | null = null;

  constructor(
    private readonly doc: Document,
    private readonly address: () => string = () => doc.location.href,
  ) {}

  /** The questions on the page, or null where the extension has no business. */
  scan(): Scan | null {
    const platform = platformOf(this.address());
    if (!platform) return null;
    clearNotes();
    this.questions.clear();
    this.seen.clear();
    let found: Question[];
    let heading: { organisation: string; role: string };
    if (platform === "google-forms") {
      found = googleQuestions(this.doc);
      heading = googleHeading(this.doc);
    } else {
      const reader = READERS[platform];
      const root = reader.root(this.doc);
      found = root ? htmlQuestions(root, reader) : [];
      heading = reader.heading(this.doc);
    }
    const fields = found.slice(0, 300).map((question, i): Field => {
      const key = `q${i}`;
      const now = snapshot(question);
      this.questions.set(key, question);
      this.seen.set(key, now);
      const ours = this.filled.get(question.control);
      const state = !question.answered
        ? "empty"
        : ours !== undefined && ours === now
          ? "ours"
          : "theirs";
      return { ...question.field, key, state };
    });
    const attached = !!this.attached && showsFile(this.attached.block, this.attached.filename);
    return { platform, fields, ...heading, attached };
  }

  async apply(steps: Step[], file: FilePayload | null): Promise<FieldResult[]> {
    const focused = this.doc.activeElement;
    const results: FieldResult[] = [];
    const done = new Map<FieldResult, string>();
    for (const step of steps) {
      const question = this.questions.get(step.key);
      if (!question) continue;
      const result: FieldResult = {
        key: step.key,
        label: question.field.label || "A question without a label",
        status: step.status,
        note: step.note,
      };
      results.push(result);
      if (!step.values) continue;
      // The user may have answered since the page was read.
      if (question.control.isConnected && snapshot(question) !== this.seen.get(step.key)) {
        result.status = "kept";
        result.note = "You had already answered this.";
        continue;
      }
      const outcome = await fillQuestion(question, step.values);
      if (outcome.ok) {
        const now = snapshot(question);
        this.filled.set(question.control, now);
        done.set(result, now);
      } else {
        result.status = "look";
        result.note = outcome.note;
      }
    }

    if (file) {
      const question = this.questions.get(file.key);
      const result = results.find(({ key }) => key === file.key);
      if (question && result) {
        const ok = await attachFile(question, file);
        result.status = ok ? "filled" : "look";
        result.note = ok ? "" : "The page did not take the file. Attach your resume by hand.";
        if (ok) {
          this.attached = { block: question.block, filename: file.filename };
          this.filled.set(question.control, snapshot(question));
        }
      }
    }

    // Some pages read the resume and fill fields from it, over what was there.
    for (const [result, value] of done) {
      const question = this.questions.get(result.key)!;
      if (question.control.isConnected && snapshot(question) !== value) {
        result.status = "look";
        result.note = "The page changed this after it was filled.";
      }
    }
    for (const result of results) {
      const question = this.questions.get(result.key)!;
      const leftEmpty = !done.has(result) && ["missing", "optional"].includes(result.status);
      if (leftEmpty && result.key !== file?.key && snapshot(question) !== this.seen.get(result.key)) {
        result.status = "look";
        result.note = "This was filled in meanwhile, perhaps by the page from your resume.";
      }
      addNote(question.block, question.control, result.status, result.note);
    }
    if (focused instanceof HTMLElement && focused !== this.doc.body) {
      focused.focus({ preventScroll: true });
    }
    return results;
  }

  clear(): void {
    clearNotes();
  }
}
