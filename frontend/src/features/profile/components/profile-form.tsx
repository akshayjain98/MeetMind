"use client";

import { PlusIcon, Trash2Icon } from "lucide-react";
import { useState } from "react";
import { Controller, useFieldArray, useForm } from "react-hook-form";

import { FormField, describedBy } from "@/components/forms/form-field";
import { SaveBar } from "@/components/forms/save-bar";
import { FormSection } from "@/components/forms/section";
import { applyServerErrors, describeSaveError } from "@/components/forms/server-errors";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { useUnsavedChangesWarning } from "@/hooks/use-unsaved-changes-warning";

import type { ProfileRead } from "../api";
import {
  ANSWER_LENGTHS,
  EMPTY_EXPERIENCE,
  EMPTY_SKILL,
  type ProfileFormValues,
  SKILL_LEVELS,
  TONES,
  mapServerPath,
  toFormValues,
  toPayload,
} from "../form-model";

const NO_LEVEL = "__none__"; // Radix Select can't use "" as an item value.
const HEADLINE_HINT = "e.g. Senior Backend Engineer";

interface ProfileFormProps {
  initial: ProfileRead;
  onSave: (payload: ReturnType<typeof toPayload>) => Promise<ProfileRead>;
}

export function ProfileForm({ initial, onSave }: ProfileFormProps) {
  const form = useForm<ProfileFormValues>({ defaultValues: toFormValues(initial), mode: "onTouched" });
  const { register, control, handleSubmit, reset, setError, formState } = form;
  const { errors, isDirty, isSubmitting } = formState;
  const [formErrors, setFormErrors] = useState<string[]>([]);

  const experience = useFieldArray({ control, name: "experience" });
  const skills = useFieldArray({ control, name: "technical_skills" });
  const responsibilities = useFieldArray({ control, name: "responsibilities" });

  useUnsavedChangesWarning(isDirty);

  const onSubmit = handleSubmit(async (values) => {
    setFormErrors([]);
    try {
      const saved = await onSave(toPayload(values));
      reset(toFormValues(saved)); // new baseline: form is clean again
    } catch (error) {
      setFormErrors(describeSaveError(error, (apiError) =>
        applyServerErrors(apiError, setError, mapServerPath),
      ));
    }
  });

  return (
    <form noValidate onSubmit={onSubmit} className="grid gap-6" aria-label="Profile">
      {formErrors.length > 0 && (
        <Alert variant="destructive">
          <AlertDescription>
            <ul className="list-disc pl-4">
              {formErrors.map((m) => (
                <li key={m}>{m}</li>
              ))}
            </ul>
          </AlertDescription>
        </Alert>
      )}

      <FormSection title="Basics" description="How you'd introduce yourself in an interview.">
        <div className="grid gap-4 sm:grid-cols-2">
          <FormField id="full_name" label="Full name" required error={errors.full_name?.message}>
            <Input
              id="full_name"
              aria-invalid={!!errors.full_name}
              aria-describedby={describedBy("full_name", errors.full_name?.message)}
              {...register("full_name", {
                required: "Enter your name.",
                maxLength: { value: 200, message: "At most 200 characters." },
              })}
            />
          </FormField>
          <FormField
            id="headline"
            label="Headline"
            hint={HEADLINE_HINT}
            error={errors.headline?.message}
          >
            <Input
              id="headline"
              aria-describedby={describedBy("headline", errors.headline?.message, HEADLINE_HINT)}
              {...register("headline", { maxLength: { value: 200, message: "At most 200 characters." } })}
            />
          </FormField>
          <FormField
            id="years_of_experience"
            label="Years of experience"
            error={errors.years_of_experience?.message}
          >
            <Input
              id="years_of_experience"
              type="number"
              inputMode="decimal"
              min={0}
              max={80}
              step={0.5}
              aria-invalid={!!errors.years_of_experience}
              {...register("years_of_experience", {
                validate: (v) =>
                  v === "" || (Number(v) >= 0 && Number(v) <= 80) || "Between 0 and 80.",
              })}
            />
          </FormField>
        </div>
        <FormField id="summary" label="Professional summary" error={errors.summary?.message}>
          <Textarea id="summary" rows={4} {...register("summary")} />
        </FormField>
      </FormSection>

      <FormSection
        title="Communication style"
        description="Shapes how suggested answers sound, so they come out in your voice."
      >
        <div className="grid gap-4 sm:grid-cols-3">
          <FormField id="tone" label="Tone">
            <Controller
              control={control}
              name="communication_style.tone"
              render={({ field }) => (
                <Select value={field.value} onValueChange={field.onChange}>
                  <SelectTrigger id="tone" className="w-full">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {TONES.map((t) => (
                      <SelectItem key={t.value} value={t.value}>
                        {t.label}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              )}
            />
          </FormField>
          <FormField id="answer_length" label="Answer length">
            <Controller
              control={control}
              name="communication_style.answer_length"
              render={({ field }) => (
                <Select value={field.value} onValueChange={field.onChange}>
                  <SelectTrigger id="answer_length" className="w-full">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {ANSWER_LENGTHS.map((t) => (
                      <SelectItem key={t.value} value={t.value}>
                        {t.label}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              )}
            />
          </FormField>
          <FormField
            id="language"
            label="Language"
            hint="e.g. en, en-GB, de"
            error={errors.communication_style?.language?.message}
          >
            <Input
              id="language"
              aria-invalid={!!errors.communication_style?.language}
              {...register("communication_style.language", {
                pattern: { value: /^[a-z]{2,3}(-[A-Z]{2})?$/, message: "Use a code like en or en-GB." },
              })}
            />
          </FormField>
        </div>
        <FormField
          id="style_notes"
          label="Notes for the copilot"
          hint="e.g. Avoid buzzwords; mention trade-offs."
          error={errors.communication_style?.notes?.message}
        >
          <Textarea
            id="style_notes"
            rows={2}
            {...register("communication_style.notes", {
              maxLength: { value: 2000, message: "At most 2000 characters." },
            })}
          />
        </FormField>
      </FormSection>

      <FormSection
        title="Technical skills"
        action={
          <Button type="button" variant="outline" size="sm" onClick={() => skills.append(EMPTY_SKILL)}>
            <PlusIcon aria-hidden /> Add skill
          </Button>
        }
      >
        {skills.fields.length === 0 && <p className="text-muted-foreground text-sm">No skills yet.</p>}
        {skills.fields.map((row, i) => {
          const rowErrors = errors.technical_skills?.[i];
          return (
            <div key={row.id} className="grid items-start gap-3 sm:grid-cols-[1fr_12rem_7rem_auto]">
              <FormField id={`skill-${i}-name`} label="Skill" required error={rowErrors?.name?.message}>
                <Input
                  id={`skill-${i}-name`}
                  aria-invalid={!!rowErrors?.name}
                  {...register(`technical_skills.${i}.name`, { required: "Enter a skill." })}
                />
              </FormField>
              <FormField id={`skill-${i}-level`} label="Level">
                <Controller
                  control={control}
                  name={`technical_skills.${i}.level`}
                  render={({ field }) => (
                    <Select
                      value={field.value === "" ? NO_LEVEL : field.value}
                      onValueChange={(v) => field.onChange(v === NO_LEVEL ? "" : v)}
                    >
                      <SelectTrigger id={`skill-${i}-level`} className="w-full">
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value={NO_LEVEL}>Not specified</SelectItem>
                        {SKILL_LEVELS.map((l) => (
                          <SelectItem key={l.value} value={l.value}>
                            {l.label}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  )}
                />
              </FormField>
              <FormField id={`skill-${i}-years`} label="Years" error={rowErrors?.years?.message}>
                <Input
                  id={`skill-${i}-years`}
                  type="number"
                  min={0}
                  max={60}
                  step={0.5}
                  {...register(`technical_skills.${i}.years`, {
                    validate: (v) => v === "" || (Number(v) >= 0 && Number(v) <= 60) || "0–60",
                  })}
                />
              </FormField>
              <RemoveButton label={`Remove skill ${i + 1}`} onClick={() => skills.remove(i)} />
            </div>
          );
        })}
      </FormSection>

      <FormSection
        title="Responsibilities"
        description="What you're typically accountable for."
        action={
          <Button type="button" variant="outline" size="sm" onClick={() => responsibilities.append({ value: "" })}>
            <PlusIcon aria-hidden /> Add responsibility
          </Button>
        }
      >
        {responsibilities.fields.length === 0 && (
          <p className="text-muted-foreground text-sm">No responsibilities yet.</p>
        )}
        {responsibilities.fields.map((row, i) => {
          const message = errors.responsibilities?.[i]?.value?.message;
          return (
            <div key={row.id} className="grid items-start gap-3 sm:grid-cols-[1fr_auto]">
              <FormField id={`resp-${i}`} label={`Responsibility ${i + 1}`} error={message}>
                <Input
                  id={`resp-${i}`}
                  aria-invalid={!!message}
                  {...register(`responsibilities.${i}.value`, { required: "Enter a responsibility or remove it." })}
                />
              </FormField>
              <RemoveButton label={`Remove responsibility ${i + 1}`} onClick={() => responsibilities.remove(i)} />
            </div>
          );
        })}
      </FormSection>

      <FormSection
        title="Experience"
        description="Recent roles. Leave “To” empty for your current role."
        action={
          <Button type="button" variant="outline" size="sm" onClick={() => experience.append(EMPTY_EXPERIENCE)}>
            <PlusIcon aria-hidden /> Add role
          </Button>
        }
      >
        {experience.fields.length === 0 && <p className="text-muted-foreground text-sm">No roles yet.</p>}
        {experience.fields.map((row, i) => {
          const e = errors.experience?.[i];
          return (
            <fieldset key={row.id} className="grid gap-4 rounded-lg border p-4">
              <legend className="px-1 text-sm font-medium">Role {i + 1}</legend>
              <div className="grid gap-4 sm:grid-cols-2">
                <FormField id={`exp-${i}-company`} label="Company" required error={e?.company?.message}>
                  <Input
                    id={`exp-${i}-company`}
                    aria-invalid={!!e?.company}
                    {...register(`experience.${i}.company`, { required: "Enter the company." })}
                  />
                </FormField>
                <FormField id={`exp-${i}-title`} label="Title" required error={e?.title?.message}>
                  <Input
                    id={`exp-${i}-title`}
                    aria-invalid={!!e?.title}
                    {...register(`experience.${i}.title`, { required: "Enter your title." })}
                  />
                </FormField>
                <FormField id={`exp-${i}-start`} label="From" error={e?.start?.message}>
                  <Input id={`exp-${i}-start`} type="month" {...register(`experience.${i}.start`)} />
                </FormField>
                <FormField id={`exp-${i}-end`} label="To" error={e?.end?.message}>
                  <Input
                    id={`exp-${i}-end`}
                    type="month"
                    {...register(`experience.${i}.end`, {
                      validate: (end, all) => {
                        const start = all.experience[i]?.start;
                        return !end || !start || end >= start || "Can't be before the start.";
                      },
                    })}
                  />
                </FormField>
              </div>
              <FormField
                id={`exp-${i}-highlights`}
                label="Highlights"
                hint="One per line."
                error={e?.highlights?.message}
              >
                <Textarea id={`exp-${i}-highlights`} rows={3} {...register(`experience.${i}.highlights`)} />
              </FormField>
              <div className="flex justify-end">
                <Button type="button" variant="ghost" size="sm" onClick={() => experience.remove(i)}>
                  <Trash2Icon aria-hidden /> Remove role
                </Button>
              </div>
            </fieldset>
          );
        })}
      </FormSection>

      <SaveBar dirty={isDirty} saving={isSubmitting} onDiscard={() => reset()} />
    </form>
  );
}

function RemoveButton({ label, onClick }: { label: string; onClick: () => void }) {
  return (
    <Button type="button" variant="ghost" size="icon" className="mt-7" aria-label={label} onClick={onClick}>
      <Trash2Icon aria-hidden />
    </Button>
  );
}
