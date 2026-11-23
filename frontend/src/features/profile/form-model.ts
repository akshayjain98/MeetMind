import type { Schemas } from "@/lib/api/client";

import type { ProfileRead, ProfileUpdate } from "./api";

type Style = Schemas["CommunicationStyle"];
export type Tone = NonNullable<Style["tone"]>;
export type AnswerLength = NonNullable<Style["answer_length"]>;
export type SkillLevel = NonNullable<Schemas["Skill"]["level"]>;

export const TONES: { value: Tone; label: string }[] = [
  { value: "conversational", label: "Conversational" },
  { value: "professional", label: "Professional" },
  { value: "technical", label: "Technical" },
];
export const ANSWER_LENGTHS: { value: AnswerLength; label: string }[] = [
  { value: "brief", label: "Brief (1–2 sentences)" },
  { value: "standard", label: "Standard (short paragraph)" },
  { value: "detailed", label: "Detailed" },
];
export const SKILL_LEVELS: { value: SkillLevel; label: string }[] = [
  { value: "beginner", label: "Beginner" },
  { value: "intermediate", label: "Intermediate" },
  { value: "advanced", label: "Advanced" },
  { value: "expert", label: "Expert" },
];

/**
 * Form state is string-based (what inputs produce); the API shape is typed and nullable.
 * Mapping lives here so it can be unit-tested without rendering.
 */
export interface ProfileFormValues {
  full_name: string;
  headline: string;
  summary: string;
  years_of_experience: string;
  experience: { company: string; title: string; start: string; end: string; highlights: string }[];
  technical_skills: { name: string; level: SkillLevel | ""; years: string }[];
  responsibilities: { value: string }[];
  communication_style: { tone: Tone; answer_length: AnswerLength; language: string; notes: string };
}

const str = (v: string | null | undefined) => v ?? "";
const num = (v: number | null | undefined) => (v === null || v === undefined ? "" : String(v));
const nullable = (v: string) => (v.trim() === "" ? null : v.trim());
const nullableNumber = (v: string) => (v.trim() === "" ? null : Number(v));

export function toFormValues(p: ProfileRead): ProfileFormValues {
  const style = p.communication_style;
  return {
    full_name: p.full_name,
    headline: str(p.headline),
    summary: str(p.summary),
    years_of_experience: num(p.years_of_experience),
    experience: (p.experience ?? []).map((e) => ({
      company: e.company,
      title: e.title,
      start: str(e.start),
      end: str(e.end),
      highlights: (e.highlights ?? []).join("\n"),
    })),
    technical_skills: (p.technical_skills ?? []).map((s) => ({
      name: s.name,
      level: s.level ?? "",
      years: num(s.years),
    })),
    responsibilities: (p.responsibilities ?? []).map((value) => ({ value })),
    communication_style: {
      tone: style?.tone ?? "conversational",
      answer_length: style?.answer_length ?? "brief",
      language: style?.language ?? "en",
      notes: str(style?.notes),
    },
  };
}

export function toPayload(v: ProfileFormValues): ProfileUpdate {
  return {
    full_name: v.full_name.trim(),
    headline: nullable(v.headline),
    summary: nullable(v.summary),
    years_of_experience: nullableNumber(v.years_of_experience),
    experience: v.experience.map((e) => ({
      company: e.company.trim(),
      title: e.title.trim(),
      start: nullable(e.start),
      end: nullable(e.end),
      highlights: e.highlights
        .split("\n")
        .map((line) => line.trim())
        .filter(Boolean),
    })),
    technical_skills: v.technical_skills.map((s) => ({
      name: s.name.trim(),
      level: s.level === "" ? null : s.level,
      years: nullableNumber(s.years),
    })),
    responsibilities: v.responsibilities.map((r) => r.value.trim()),
    communication_style: {
      tone: v.communication_style.tone,
      answer_length: v.communication_style.answer_length,
      language: v.communication_style.language.trim() || "en",
      notes: nullable(v.communication_style.notes),
    },
  };
}

/** Translate API error paths to form field names (`null` = no matching input). */
export function mapServerPath(apiPath: string): string | null {
  const parts = apiPath.split(".");
  if (parts[0] === "responsibilities" && parts.length === 2) return `${apiPath}.value`;
  if (parts[0] === "experience" && parts[2] === "highlights") return parts.slice(0, 3).join(".");
  if (parts[0] === "technical_skills" && parts.length === 1) return null; // e.g. duplicate skill
  return apiPath;
}

export const EMPTY_EXPERIENCE = { company: "", title: "", start: "", end: "", highlights: "" };
export const EMPTY_SKILL = { name: "", level: "" as const, years: "" };
