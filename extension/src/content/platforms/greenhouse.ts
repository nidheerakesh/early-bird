import { clean } from "../../shared/text";
import { fromTitle } from "../../shared/page-title";
import { textOf } from "../dom";
import { likeliestForm, type PlatformReader } from "../questions";

/**
 * Two generations of pages. Newer ones (job-boards.greenhouse.io) are a React app whose fields
 * have ids like first_name and question_123 and whose lists are drawn by react-select. Older ones
 * (boards.greenhouse.io) are plain forms with names like job_application[first_name].
 */
export const greenhouse: PlatformReader = {
  root: (doc) =>
    doc.querySelector("#application-form, form#application_form, .application--form form") ??
    likeliestForm(doc),
  blocks:
    ".text-input-wrapper, .select, .file-upload, .phone-input, .field-wrapper, .field, fieldset",
  blockLabels: ["label, legend, .label, .upload-label"],
  heading(doc) {
    const guess = fromTitle("greenhouse", doc.title);
    return {
      role:
        guess.role ||
        clean(textOf(doc.querySelector(".job__title h1, h1.app-title, h1.section-header, h1")), 200),
      organisation:
        guess.organisation ||
        clean(textOf(doc.querySelector(".company-name")).replace(/^at\s+/i, ""), 200),
    };
  },
};
