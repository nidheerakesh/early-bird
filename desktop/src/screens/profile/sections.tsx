import { type KeyboardEvent, type ReactNode, useEffect, useRef, useState } from "react";
import { CATEGORY_LABELS } from "@/lib/format";
import type { RoleCategory } from "@/lib/types";
import { Section } from "@/screens/settings/parts";
import { Button, Checkbox, TextArea, TextField } from "@/ui";
import type { SectionProps } from ".";
import { EMPTY_EDUCATION, EMPTY_PROJECT } from "./form";

const SHORT = 200;

/** Two fields side by side where there is room. */
function Pair({ children }: { children: ReactNode }) {
  return <div className="grid items-start gap-4 @xl:grid-cols-2">{children}</div>;
}

export function Studies({ form, errors, change }: SectionProps) {
  const categories = Object.keys(CATEGORY_LABELS) as RoleCategory[];
  const toggle = (category: RoleCategory, on: boolean) =>
    change(
      "interests",
      categories.filter((item) => (item === category ? on : form.interests.includes(item))),
    );
  return (
    <Section
      title="Studies"
      intro={
        <p>
          Your batch year, branch, semester and CPI decide which openings show as eligible. Fill in
          all four for the most accurate list.
        </p>
      }
    >
      <Pair>
        <TextField
          label="Batch year"
          hint="The year you graduate"
          inputMode="numeric"
          value={form.batch_year}
          onChange={(event) => change("batch_year", event.target.value)}
          error={errors.batch_year}
        />
        <TextField
          label="Current semester"
          hint="1 to 12"
          inputMode="numeric"
          value={form.semester}
          onChange={(event) => change("semester", event.target.value)}
          error={errors.semester}
        />
      </Pair>
      <TextField
        label="Branch"
        hint="The full name, such as Computer Science and Engineering"
        maxLength={SHORT}
        value={form.branch}
        onChange={(event) => change("branch", event.target.value)}
        error={errors.branch}
      />
      <Pair>
        <TextField
          label="CPI"
          hint="Out of 10"
          inputMode="decimal"
          value={form.cpi}
          onChange={(event) => change("cpi", event.target.value)}
          error={errors.cpi}
        />
      </Pair>
      <fieldset>
        <legend className="font-semibold">Interests</legend>
        <p className="text-muted">Used to pick the openings in your morning email.</p>
        {categories.map((category) => (
          <Checkbox
            key={category}
            label={CATEGORY_LABELS[category]}
            checked={form.interests.includes(category)}
            onChange={(event) => toggle(category, event.target.checked)}
          />
        ))}
      </fieldset>
    </Section>
  );
}

export function Contact({ form, errors, change }: SectionProps) {
  const field = (
    name: keyof typeof form.contact,
    label: string,
    more: { type?: string; autoComplete?: string; hint?: string } = {},
  ) => (
    <TextField
      label={label}
      maxLength={SHORT}
      value={form.contact[name]}
      onChange={(event) =>
        change("contact", { ...form.contact, [name]: event.target.value }, `contact.${name}`)
      }
      error={errors[`contact.${name}`]}
      {...more}
    />
  );
  return (
    <Section title="Contact" intro={<p>Easy apply puts these on application forms.</p>}>
      <Pair>
        {field("first_name", "First name", { autoComplete: "given-name" })}
        {field("last_name", "Last name", { autoComplete: "family-name" })}
      </Pair>
      {field("phone", "Phone", {
        type: "tel",
        autoComplete: "tel",
        hint: "With the country code, such as +91",
      })}
      {field("email", "Email for applications", {
        type: "email",
        autoComplete: "email",
        hint: "Leave empty to use the email you sign in with",
      })}
      <Pair>
        {field("city", "City", { autoComplete: "address-level2" })}
        {field("state", "State", { autoComplete: "address-level1" })}
      </Pair>
      <Pair>{field("country", "Country", { autoComplete: "country-name" })}</Pair>
    </Section>
  );
}

/** One entry of a list, with its own heading and a way to remove it. */
function Entry({
  heading,
  onRemove,
  children,
}: {
  heading: string;
  onRemove: () => void;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDivElement>(null);
  // A new entry takes the focus before the save bar appears, which could then cover it.
  useEffect(() => {
    const focused = document.activeElement;
    if (ref.current?.contains(focused)) focused?.scrollIntoView?.({ block: "nearest" });
  }, []);
  return (
    <div
      ref={ref}
      role="group"
      aria-label={heading}
      className="border-line flex flex-col gap-4 border-t pt-4 first:border-t-0 first:pt-0"
    >
      <div className="flex items-center justify-between gap-4">
        <h3 className="font-semibold">{heading}</h3>
        <Button
          kind="quiet"
          className="-mr-4"
          aria-label={`Remove ${heading.toLowerCase()}`}
          onClick={onRemove}
        >
          Remove
        </Button>
      </div>
      {children}
    </div>
  );
}

function replace<T>(all: T[], at: number, change: Partial<T>): T[] {
  return all.map((item, index) => (index === at ? { ...item, ...change } : item));
}

const without = <T,>(all: T[], at: number) => all.filter((_, index) => index !== at);

export function Education({ form, errors, change }: SectionProps) {
  const [added, setAdded] = useState(-1);
  const rows = form.education;
  return (
    <Section title="Education" intro={<p>Put the most recent first.</p>}>
      {rows.map((item, at) => {
        const field = (
          name: keyof typeof item,
          label: string,
          more: { hint?: string; inputMode?: "numeric" } = {},
        ) => (
          <TextField
            label={label}
            maxLength={SHORT}
            autoFocus={name === "institution" && at === added}
            value={item[name]}
            onChange={(event) =>
              change(
                "education",
                replace(rows, at, { [name]: event.target.value }),
                `education.${at}.${name}`,
              )
            }
            error={errors[`education.${at}.${name}`]}
            {...more}
          />
        );
        return (
          <Entry
            key={at}
            heading={`Education ${at + 1}`}
            onRemove={() => {
              setAdded(-1);
              change("education", without(rows, at));
            }}
          >
            {field("institution", "School or college")}
            <Pair>
              {field("degree", "Degree", { hint: "Such as B.Tech or Class 12" })}
              {field("field", "Subject")}
            </Pair>
            <Pair>
              {field("start_year", "Start year", { inputMode: "numeric" })}
              {field("end_year", "End year", {
                inputMode: "numeric",
                hint: "The expected year, if not finished",
              })}
            </Pair>
            <Pair>{field("score", "Score", { hint: "Such as 8.4 CPI or 91%" })}</Pair>
          </Entry>
        );
      })}
      <div>
        <Button
          disabled={rows.length >= 10}
          onClick={() => {
            setAdded(rows.length);
            change("education", [...rows, EMPTY_EDUCATION]);
          }}
        >
          Add education
        </Button>
      </div>
    </Section>
  );
}

export function Skills({ form, errors, change }: SectionProps) {
  const [typed, setTyped] = useState("");
  const add = () => {
    const known = new Set(form.skills.map((skill) => skill.toLowerCase()));
    const next = typed
      .split(/[,\n]/)
      .map((skill) => skill.trim().slice(0, SHORT))
      .filter(
        (skill) => skill && !known.has(skill.toLowerCase()) && known.add(skill.toLowerCase()),
      );
    setTyped("");
    if (next.length > 0) change("skills", [...form.skills, ...next].slice(0, 100));
  };
  const onKeyDown = (event: KeyboardEvent) => {
    if (event.key !== "Enter" || !typed.trim()) return;
    event.preventDefault();
    add();
  };
  const error = Object.entries(errors).find(([field]) => field.split(".")[0] === "skills")?.[1];
  return (
    <Section title="Skills">
      {form.skills.length > 0 && (
        <ul className="flex flex-wrap gap-2" aria-label="Your skills">
          {form.skills.map((skill, at) => (
            <li
              key={skill}
              className="border-line flex max-w-full items-center rounded border pl-3 break-words"
            >
              <span className="min-w-0">{skill}</span>
              <Button
                kind="quiet"
                className="px-3"
                aria-label={`Remove ${skill}`}
                onClick={() => change("skills", without(form.skills, at))}
              >
                Remove
              </Button>
            </li>
          ))}
        </ul>
      )}
      <div className="flex items-start gap-2">
        <div className="flex-1">
          <TextField
            label="Add a skill"
            hint="Press Enter to add it. Separate several with commas."
            value={typed}
            disabled={form.skills.length >= 100}
            onChange={(event) => setTyped(event.target.value)}
            onKeyDown={onKeyDown}
            // Typed text that was never added would be lost on moving to another part.
            onBlur={add}
            error={error}
          />
        </div>
        <Button className="mt-6" onClick={add}>
          Add
        </Button>
      </div>
    </Section>
  );
}

export function Projects({ form, errors, change }: SectionProps) {
  const [added, setAdded] = useState(-1);
  const rows = form.projects;
  return (
    <Section title="Projects">
      {rows.map((item, at) => {
        const field = (name: keyof typeof item) => ({
          value: item[name],
          onChange: (event: { target: { value: string } }) =>
            change(
              "projects",
              replace(rows, at, { [name]: event.target.value }),
              `projects.${at}.${name}`,
            ),
          error: errors[`projects.${at}.${name}`],
        });
        return (
          <Entry
            key={at}
            heading={`Project ${at + 1}`}
            onRemove={() => {
              setAdded(-1);
              change("projects", without(rows, at));
            }}
          >
            <TextField
              label="Title"
              maxLength={SHORT}
              autoFocus={at === added}
              {...field("title")}
            />
            <TextArea label="Description" maxLength={5000} {...field("description")} />
            <TextField
              label="Link"
              type="url"
              maxLength={SHORT}
              hint="The full address, starting with https://"
              {...field("link")}
            />
          </Entry>
        );
      })}
      <div>
        <Button
          disabled={rows.length >= 30}
          onClick={() => {
            setAdded(rows.length);
            change("projects", [...rows, EMPTY_PROJECT]);
          }}
        >
          Add project
        </Button>
      </div>
    </Section>
  );
}

export function LinksPart({ form, errors, change }: SectionProps) {
  const field = (name: keyof typeof form.links, label: string) => (
    <TextField
      label={label}
      type="url"
      maxLength={SHORT}
      value={form.links[name]}
      onChange={(event) =>
        change("links", { ...form.links, [name]: event.target.value }, `links.${name}`)
      }
      error={errors[`links.${name}`]}
    />
  );
  return (
    <Section title="Links" intro={<p>Use full addresses, starting with https://.</p>}>
      {field("linkedin", "LinkedIn")}
      {field("github", "GitHub")}
      {field("portfolio", "Portfolio")}
      {field("other", "Other")}
    </Section>
  );
}

const COMMON_QUESTIONS = [
  "What is your notice period?",
  "When can you start?",
  "Are you legally authorised to work in India?",
  "Do you need visa sponsorship?",
  "Are you willing to relocate?",
  "What are your salary or stipend expectations?",
  "How did you hear about this opening?",
];

export function Answers({ form, errors, change }: SectionProps) {
  const [added, setAdded] = useState({ at: -1, field: "question" });
  const rows = form.answers;
  const full = rows.length >= 100;
  const add = (question: string) => {
    setAdded({ at: rows.length, field: question ? "answer" : "question" });
    change("answers", [...rows, { question, answer: "" }]);
  };
  const asked = new Set(rows.map((row) => row.question.trim().toLowerCase()));
  const offered = COMMON_QUESTIONS.filter((question) => !asked.has(question.toLowerCase()));
  return (
    <Section
      title="Saved answers"
      intro={
        <p>
          Easy apply uses these when a form asks the same question. Only what you write here is
          filled in, and you check it before you submit.
        </p>
      }
    >
      {rows.map((item, at) => (
        <Entry
          key={at}
          heading={`Answer ${at + 1}`}
          onRemove={() => {
            setAdded({ at: -1, field: "question" });
            change("answers", without(rows, at));
          }}
        >
          <TextField
            label="Question"
            maxLength={500}
            autoFocus={at === added.at && added.field === "question"}
            value={item.question}
            onChange={(event) =>
              change(
                "answers",
                replace(rows, at, { question: event.target.value }),
                `answers.${at}.question`,
              )
            }
            error={errors[`answers.${at}.question`]}
          />
          <TextArea
            label="Your answer"
            rows={2}
            maxLength={5000}
            autoFocus={at === added.at && added.field === "answer"}
            value={item.answer}
            onChange={(event) =>
              change(
                "answers",
                replace(rows, at, { answer: event.target.value }),
                `answers.${at}.answer`,
              )
            }
            error={errors[`answers.${at}.answer`]}
          />
        </Entry>
      ))}
      <div>
        <Button disabled={full} onClick={() => add("")}>
          Add a question
        </Button>
      </div>
      {offered.length > 0 && (
        <div className="border-line border-t pt-4">
          <h3 className="font-semibold">Common questions</h3>
          <p className="text-muted">Choose one to write your own answer to it.</p>
          <ul className="mt-2 flex flex-col items-start">
            {offered.map((question) => (
              <li key={question}>
                <Button
                  kind="quiet"
                  className="-ml-4 text-left"
                  disabled={full}
                  aria-label={`Answer: ${question}`}
                  onClick={() => add(question)}
                >
                  {question}
                </Button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </Section>
  );
}
