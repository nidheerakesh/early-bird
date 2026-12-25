import { normalise } from "./text";

/** Words that mean the same in a role and in a resume's label. */
const TOPICS: Record<string, RegExp> = {
  "machine learning": /\b(ml|ai|machine learning|deep learning|nlp|computer vision|genai|llms?)\b/,
  data: /\b(data|analytics|analyst|bi|sql)\b/,
  research: /\b(research|researcher|phd|academic|fellowship)\b/,
  frontend: /\b(front ?end|react|ui|web)\b/,
  backend: /\b(back ?end|api|server|platform)\b/,
  "full stack": /\bfull ?stack\b/,
  mobile: /\b(mobile|android|ios|flutter)\b/,
  security: /\b(security|infosec|cyber)\b/,
  "cloud and operations": /\b(devops|sre|cloud|infrastructure)\b/,
  hardware: /\b(hardware|embedded|vlsi|firmware|electronics)\b/,
  design: /\b(design|designer|ux)\b/,
  "software development": /\b(sde|swe|software|developer|development|programmer)\b/,
};

function topics(text: string): string[] {
  const words = normalise(text);
  return Object.keys(TOPICS).filter((topic) => TOPICS[topic]!.test(words));
}

/**
 * A resume whose label fits the role better than the default one does. Nothing is suggested when
 * two fit equally well, because there is no honest way to choose between them.
 */
export function suggestResume<R extends { id: string; label: string; is_default: boolean }>(
  resumes: readonly R[],
  role: string,
): { resume: R; reason: string } | null {
  const wanted = topics(role);
  if (wanted.length === 0) return null;
  const scored = resumes
    .map((resume) => ({ resume, shared: topics(resume.label).filter((t) => wanted.includes(t)) }))
    .sort((a, b) => b.shared.length - a.shared.length);
  const [best, next] = scored;
  if (!best || best.shared.length === 0 || best.resume.is_default) return null;
  if (next && next.shared.length === best.shared.length) return null;
  return {
    resume: best.resume,
    reason: `“${best.resume.label}” may fit better: its label and this role are both about ${best.shared.join(" and ")}.`,
  };
}
