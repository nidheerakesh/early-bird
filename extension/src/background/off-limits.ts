/**
 * Questions that only the user may answer: about who they are, or where answering is a promise.
 * They are never filled, not even from a saved answer.
 */
import type { Field } from "../shared/types";
import { normalise } from "../shared/text";

const SECRET = /\b(password|passcode|otp|one time (code|password)|verification code|\w*captcha\w*)\b/;

const ABOUT_THE_PERSON = new RegExp(
  [
    "gender",
    "sex",
    "race",
    "racial",
    "ethnic\\w*",
    "hispanic",
    "latin[oax]",
    "veteran\\w*",
    "military (status|service)",
    "disab\\w+",
    "differently abled",
    "pwd",
    "sexual\\w*",
    "lgbt\\w*",
    "transgender",
    "pronouns?",
    "religio\\w*",
    "caste",
    "(reservation|social|community) category",
    "sc st",
    "obc",
    "ews",
    "marital",
    "pregnan\\w*",
    "age",
    "how old",
    "date of birth",
    "birth ?(date|day)",
    "dob",
    "nationality",
    "citizenship",
    "self identif\\w*",
    "demographic\\w*",
    "eeoc?",
    "equal (employment )?opportunity",
  ]
    .map((words) => `\\b${words}\\b`)
    .join("|"),
);

const PROMISE =
  /\b(i|we) (\w+ )?(agree|accept|consent|certify|confirm|declare|acknowledge|understand|authori[sz]e|affirm|undertake)\b|\b(do you|by \w+ing) (\w+ )?(agree|consent|acknowledge|certify)\b|\b(consent|gdpr|declaration|signature|sign here|undertaking|acknowledge?ment)\b|\be ?sign\b|\b(privacy|cookie) (policy|notice|statement)\b|\bterms (and|of|&)\b|\bdata (processing|protection|retention)\b|\brecord .* as the email\b|\bto (certify|sign)\b/;

/** Under such a heading even a name is a signature. */
const PROMISE_SECTION = /\b(declaration|signature|undertaking|consent)\b/;

/** Choices that give such a question away, whatever its label says. */
const TELLING_OPTION =
  /\b(obc|ews|non ?binary|transgender)\b|\b((prefer|choose|wish|want) not to|decline to|(dont|do not) (want|wish) to) (say|answer|disclose|self identify|identify|specify)\b/;

export function offLimits(field: Field): string | null {
  // "customer_consent" and "eeoc[gender]" have to read as separate words.
  const names = normalise(`${field.name} ${field.id}`.replace(/([a-z])([A-Z])/g, "$1 $2"));
  const label = normalise(field.label);
  const everything = `${label} | ${names}`;
  if (field.inputType === "password" || SECRET.test(everything)) {
    return "Passwords and codes are for you to enter.";
  }
  const section = normalise(field.section);
  if (field.kind === "tick" || PROMISE.test(everything) || PROMISE_SECTION.test(section)) {
    return "Read this and decide yourself.";
  }
  if (
    ABOUT_THE_PERSON.test(everything) ||
    label === "category" ||
    ABOUT_THE_PERSON.test(section) ||
    field.options.some((option) => TELLING_OPTION.test(normalise(option)))
  ) {
    return "A question about you that only you should answer.";
  }
  return null;
}
