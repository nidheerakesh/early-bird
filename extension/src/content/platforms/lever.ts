import { clean } from "../../shared/text";
import { fromTitle } from "../../shared/page-title";
import { textOf } from "../dom";
import { likeliestForm, type PlatformReader } from "../questions";

/**
 * A plain form. Standard fields are called name, email, phone, org and urls[…]. Custom ones are
 * cards[…][field0], with their question in the .application-label beside them.
 */
export const lever: PlatformReader = {
  root: (doc) => doc.querySelector("form#application-form") ?? likeliestForm(doc),
  blocks: ".application-question, .application-additional",
  blockLabels: [".application-label", "label"],
  blockFirst: true,
  // The location has to be chosen from places Lever looks up while the user types.
  needsPicking: (el) => el.matches("input[name=location], input#location-input"),
  heading(doc) {
    const guess = fromTitle("lever", doc.title);
    const logo = doc.querySelector(".main-header-logo img")?.getAttribute("alt") ?? "";
    return {
      role: clean(textOf(doc.querySelector(".posting-headline h2")), 200) || guess.role,
      organisation: guess.organisation || clean(logo.replace(/\s+logo$/i, ""), 200),
    };
  },
};
