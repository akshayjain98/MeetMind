import type { ProjectInput, ProjectRead } from "./api";

export interface ProjectFormValues {
  name: string;
  role: string;
  country: string;
  overview: string;
  technologies: string[];
  architecture: string;
  implementation_details: string;
  contribution: string;
  features: { name: string; description: string }[];
  challenges: { challenge: string; solution: string; outcome: string }[];
}

const str = (v: string | null | undefined) => v ?? "";
const nullable = (v: string) => (v.trim() === "" ? null : v.trim());

export const EMPTY_PROJECT: ProjectFormValues = {
  name: "",
  role: "",
  country: "",
  overview: "",
  technologies: [],
  architecture: "",
  implementation_details: "",
  contribution: "",
  features: [],
  challenges: [],
};

export const EMPTY_FEATURE = { name: "", description: "" };
export const EMPTY_CHALLENGE = { challenge: "", solution: "", outcome: "" };

export function toFormValues(p: ProjectRead): ProjectFormValues {
  return {
    name: p.name,
    role: str(p.role),
    country: str(p.country),
    overview: str(p.overview),
    technologies: p.technologies ?? [],
    architecture: str(p.architecture),
    implementation_details: str(p.implementation_details),
    contribution: str(p.contribution),
    features: (p.features ?? []).map((f) => ({ name: f.name, description: str(f.description) })),
    challenges: (p.challenges ?? []).map((c) => ({
      challenge: c.challenge,
      solution: str(c.solution),
      outcome: str(c.outcome),
    })),
  };
}

export function toPayload(v: ProjectFormValues): ProjectInput {
  return {
    name: v.name.trim(),
    role: nullable(v.role),
    country: nullable(v.country),
    overview: nullable(v.overview),
    technologies: v.technologies,
    architecture: nullable(v.architecture),
    implementation_details: nullable(v.implementation_details),
    contribution: nullable(v.contribution),
    features: v.features.map((f) => ({ name: f.name.trim(), description: nullable(f.description) })),
    challenges: v.challenges.map((c) => ({
      challenge: c.challenge.trim(),
      solution: nullable(c.solution),
      outcome: nullable(c.outcome),
    })),
  };
}

/** Rough readiness signal for the UI: which fields the copilot relies on most are still empty. */
export function missingKeyFields(
  v: Pick<ProjectFormValues, "overview" | "contribution" | "technologies" | "architecture">,
): string[] {
  const missing: string[] = [];
  if (!v.overview.trim()) missing.push("overview");
  if (!v.contribution.trim()) missing.push("your contribution");
  if (v.technologies.length === 0) missing.push("technologies");
  if (!v.architecture.trim()) missing.push("architecture");
  return missing;
}
