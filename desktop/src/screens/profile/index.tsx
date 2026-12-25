import { useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useCallback, useRef, useState } from "react";
import { Navigate, Route, Routes, useLocation, useNavigate } from "react-router";
import { keys, useApi, useChange } from "@/lib/api";
import { bridge, OfflineError } from "@/lib/bridge";
import { useConnection } from "@/lib/connection";
import type { Me, ProfileData } from "@/lib/types";
import {
  errorText,
  fieldErrors,
  Loaded,
  OfflineNote,
  SAVE_BAR_ROOM,
  SaveBar,
  TabbedPage,
  useFocusOnMistake,
  useLeaveWarning,
} from "@/screens/settings/parts";
import { Notice, useToast } from "@/ui";
import {
  changedParts,
  type Edits,
  type Errors,
  type Part,
  type ProfileForm,
  toData,
  toForm,
  withoutBlankRows,
} from "./form";
import { Resumes } from "./resumes";
import { Answers, Contact, Education, LinksPart, Projects, Skills, Studies } from "./sections";

const SECTIONS: { path: string; label: string; parts: Part[] }[] = [
  {
    path: "studies",
    label: "Studies",
    parts: ["batch_year", "branch", "semester", "cpi", "interests"],
  },
  { path: "contact", label: "Contact", parts: ["contact"] },
  { path: "education", label: "Education", parts: ["education"] },
  { path: "skills", label: "Skills", parts: ["skills"] },
  { path: "projects", label: "Projects", parts: ["projects"] },
  { path: "links", label: "Links", parts: ["links"] },
  { path: "answers", label: "Saved answers", parts: ["answers"] },
  { path: "resumes", label: "Resumes", parts: [] },
];

export interface SectionProps {
  form: ProfileForm;
  errors: Errors;
  /** Changes one part. `at` names the field or list whose old message no longer applies. */
  change: <K extends Part>(part: K, value: ProfileForm[K], at?: string) => void;
}

/**
 * Unsaved edits, kept while the app is open. The back button cannot be stopped, so edits left
 * that way are still here on return. They belong to one user and never reach the disk.
 */
let kept: { userId: string; edits: Edits } | null = null;

export function ProfileScreen() {
  const me = useApi<Me>(keys.me, "/me");
  const profile = useApi<ProfileData>(keys.profile, "/profile");
  if (me.data && profile.data) {
    return <ProfileEditor key={me.data.id} userId={me.data.id} saved={toForm(profile.data)} />;
  }
  return (
    <TabbedPage title="Profile" tabs={tabs([], {})}>
      <OfflineNote />
      <Loaded result={me.data ? profile : me} what="your profile">
        {() => null}
      </Loaded>
    </TabbedPage>
  );
}

function tabs(changed: Part[], errors: Errors) {
  return SECTIONS.map(({ path, label, parts }) => ({
    to: `/profile/${path}`,
    label,
    note: hasError(parts, errors)
      ? "needs a fix"
      : parts.some((part) => changed.includes(part))
        ? "unsaved"
        : undefined,
  }));
}

const hasError = (parts: Part[], errors: Errors) =>
  Object.keys(errors).some((field) => parts.includes(field.split(".")[0] as Part));

function ProfileEditor({ userId, saved }: { userId: string; saved: ProfileForm }) {
  const { online } = useConnection();
  const client = useQueryClient();
  const navigate = useNavigate();
  const toast = useToast();
  const formRef = useRef<HTMLFormElement>(null);
  const [edits, setEditsState] = useState<Edits>(() => (kept?.userId === userId ? kept.edits : {}));
  const [errors, setErrors] = useState<Errors>({});
  const [problem, setProblem] = useState<string | null>(null);

  const setEdits = useCallback(
    (update: (now: Edits) => Edits) =>
      setEditsState((now) => {
        const next = update(now);
        kept = Object.keys(next).length > 0 ? { userId, edits: next } : null;
        return next;
      }),
    [userId],
  );

  const form = { ...saved, ...edits };
  const changed = changedParts(saved, edits);
  const dirty = changed.length > 0;

  const change: SectionProps["change"] = (part, value, at = part) => {
    setEdits((now) => ({ ...now, [part]: value }));
    setProblem(null);
    setErrors((now) =>
      Object.fromEntries(
        Object.entries(now).filter(([field]) => field !== at && !field.startsWith(`${at}.`)),
      ),
    );
  };

  const discard = () => {
    setEdits(() => ({}));
    setErrors({});
    setProblem(null);
  };
  const leaveWarning = useLeaveWarning({ dirty, within: "/profile", onDiscard: discard });

  const save = useChange<Partial<ProfileData>, ProfileData>(
    async (data) => {
      // Saving replaces the whole profile, so start from what the server has now. That keeps
      // parts changed on another device.
      const latest = await bridge.request<ProfileData>("GET", "/profile");
      const result = await bridge.request<ProfileData>("PUT", "/profile", {
        body: { ...latest, ...data },
      });
      client.setQueryData([...keys.profile, "/profile", {}], result);
      return result;
    },
    [keys.profile, keys.openings],
  );

  const broken = SECTIONS.find(({ parts }) => hasError(parts, errors));
  const { pathname } = useLocation();
  const focusMistake = useFocusOnMistake(
    formRef,
    !save.isPending && pathname === `/profile/${broken?.path}`,
  );

  const showErrors = (found: Errors, message: string) => {
    setErrors(found);
    const section = SECTIONS.find(({ parts }) => hasError(parts, found));
    setProblem(section ? "Some fields need a fix before this can be saved." : message);
    if (!section) return;
    navigate(`/profile/${section.path}`);
    focusMistake();
  };

  const submit = () => {
    if (!dirty || save.isPending || !online) return;
    const cleaned = withoutBlankRows(
      Object.fromEntries(changed.map((part) => [part, edits[part]])) as Edits,
    );
    setEdits(() => cleaned);
    if (changedParts(saved, cleaned).length === 0) return discard();
    const { data, errors: found } = toData(cleaned);
    if (Object.keys(found).length > 0) return showErrors(found, "");
    setErrors({});
    setProblem(null);
    save.mutate(data, {
      onSuccess: () => {
        setEdits(() => ({}));
        toast("Profile saved");
      },
      onError: (error) => {
        // The page already says it is offline, and keeps the edits.
        if (!(error instanceof OfflineError)) showErrors(fieldErrors(error), errorText(error));
      },
    });
  };

  const props: SectionProps = { form, errors, change };
  const section = (content: ReactNode) => (
    <form
      ref={formRef}
      className={SAVE_BAR_ROOM}
      noValidate
      onSubmit={(event) => {
        event.preventDefault();
        submit();
      }}
    >
      <fieldset disabled={!online || save.isPending} className="min-w-0">
        {content}
      </fieldset>
      {dirty && (
        <SaveBar label="Save changes" busy={save.isPending} onDiscard={discard}>
          Unsaved changes in {changedLabels(changed)}
        </SaveBar>
      )}
    </form>
  );

  return (
    <TabbedPage title="Profile" tabs={tabs(changed, errors)}>
      <OfflineNote />
      {problem && (
        <div className="mb-6 max-w-2xl">
          <Notice tone="danger">
            <p>{problem}</p>
          </Notice>
        </div>
      )}
      <Routes>
        <Route path="studies" element={section(<Studies {...props} />)} />
        <Route path="contact" element={section(<Contact {...props} />)} />
        <Route path="education" element={section(<Education {...props} />)} />
        <Route path="skills" element={section(<Skills {...props} />)} />
        <Route path="projects" element={section(<Projects {...props} />)} />
        <Route path="links" element={section(<LinksPart {...props} />)} />
        <Route path="answers" element={section(<Answers {...props} />)} />
        <Route path="resumes" element={<Resumes />} />
        <Route path="*" element={<Navigate to="/profile/studies" replace />} />
      </Routes>
      {leaveWarning}
    </TabbedPage>
  );
}

function changedLabels(changed: Part[]): string {
  const labels = SECTIONS.filter(({ parts }) => parts.some((part) => changed.includes(part))).map(
    ({ label }) => label,
  );
  return new Intl.ListFormat("en-IN", { type: "conjunction" }).format(labels);
}
