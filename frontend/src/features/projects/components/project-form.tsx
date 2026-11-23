"use client";

import { PlusIcon, Trash2Icon } from "lucide-react";
import { useState } from "react";
import { Controller, useFieldArray, useForm, useWatch } from "react-hook-form";

import { FormField } from "@/components/forms/form-field";
import { SaveBar } from "@/components/forms/save-bar";
import { FormSection } from "@/components/forms/section";
import { applyServerErrors, describeSaveError } from "@/components/forms/server-errors";
import { TagInput } from "@/components/forms/tag-input";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { useUnsavedChangesWarning } from "@/hooks/use-unsaved-changes-warning";

import type { ProjectInput, ProjectRead } from "../api";
import {
  EMPTY_CHALLENGE,
  EMPTY_FEATURE,
  EMPTY_PROJECT,
  type ProjectFormValues,
  missingKeyFields,
  toFormValues,
  toPayload,
} from "../form-model";

interface ProjectFormProps {
  mode: "create" | "edit";
  initial: ProjectFormValues;
  onSave: (payload: ProjectInput) => Promise<ProjectRead>;
}

const LONG = { maxLength: { value: 20_000, message: "At most 20,000 characters." } };

export function ProjectForm({ mode, initial, onSave }: ProjectFormProps) {
  const { register, control, handleSubmit, reset, setError, formState } =
    useForm<ProjectFormValues>({ defaultValues: initial, mode: "onTouched" });
  const { errors, isDirty, isSubmitting } = formState;
  const [formErrors, setFormErrors] = useState<string[]>([]);
  const features = useFieldArray({ control, name: "features" });
  const challenges = useFieldArray({ control, name: "challenges" });

  useUnsavedChangesWarning(isDirty);
  // useWatch (not watch()) so React Compiler can memoize this component.
  const [overview, contribution, technologies, architecture] = useWatch({
    control,
    name: ["overview", "contribution", "technologies", "architecture"],
  });
  const missing = missingKeyFields({ overview, contribution, technologies, architecture });

  const onSubmit = handleSubmit(async (values) => {
    setFormErrors([]);
    try {
      const saved = await onSave(toPayload(values));
      // Edit: the saved project is the new baseline. Create: start blank, because this route
      // instance stays mounted (hidden by <Activity>) and would otherwise show the old project
      // next time "New project" is opened.
      reset(mode === "edit" ? toFormValues(saved) : EMPTY_PROJECT);
    } catch (error) {
      setFormErrors(
        describeSaveError(error, (apiError) => applyServerErrors(apiError, setError)),
      );
    }
  });

  return (
    <form noValidate onSubmit={onSubmit} className="grid gap-6" aria-label="Project">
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
      {missing.length > 0 && (
        <Alert>
          <AlertDescription>
            The copilot relies most on: {missing.join(", ")}. Questions about these will get
            &ldquo;I don&apos;t have that information&rdquo; until they&apos;re filled in.
          </AlertDescription>
        </Alert>
      )}

      <FormSection title="Overview">
        <div className="grid gap-4 sm:grid-cols-3">
          <FormField id="name" label="Project name" required error={errors.name?.message}>
            <Input
              id="name"
              aria-invalid={!!errors.name}
              {...register("name", {
                required: "Enter a project name.",
                maxLength: { value: 200, message: "At most 200 characters." },
              })}
            />
          </FormField>
          <FormField id="role" label="Your role" hint="e.g. Tech Lead" error={errors.role?.message}>
            <Input id="role" {...register("role", { maxLength: { value: 200, message: "Too long." } })} />
          </FormField>
          <FormField id="country" label="Country" error={errors.country?.message}>
            <Input id="country" {...register("country", { maxLength: { value: 200, message: "Too long." } })} />
          </FormField>
        </div>
        <FormField
          id="overview"
          label="Overview"
          hint="What the project is, who it's for, and its scale."
          error={errors.overview?.message}
        >
          <Textarea id="overview" rows={4} {...register("overview", LONG)} />
        </FormField>
        <FormField
          id="technologies"
          label="Technologies"
          hint="Press Enter or comma to add."
          error={errors.technologies?.message}
        >
          <Controller
            control={control}
            name="technologies"
            render={({ field }) => (
              <TagInput
                id="technologies"
                value={field.value}
                onChange={field.onChange}
                placeholder="e.g. FastAPI"
                aria-describedby="technologies-hint"
              />
            )}
          />
        </FormField>
      </FormSection>

      <FormSection title="Your contribution" description="What you personally designed, built or decided.">
        <FormField id="contribution" label="Contribution" error={errors.contribution?.message}>
          <Textarea id="contribution" rows={5} {...register("contribution", LONG)} />
        </FormField>
      </FormSection>

      <FormSection title="Architecture & implementation">
        <FormField id="architecture" label="Architecture" error={errors.architecture?.message}>
          <Textarea id="architecture" rows={5} {...register("architecture", LONG)} />
        </FormField>
        <FormField
          id="implementation_details"
          label="Implementation details"
          hint="Patterns, data flows, notable decisions and trade-offs."
          error={errors.implementation_details?.message}
        >
          <Textarea id="implementation_details" rows={5} {...register("implementation_details", LONG)} />
        </FormField>
      </FormSection>

      <FormSection
        title="Features"
        action={
          <Button type="button" variant="outline" size="sm" onClick={() => features.append(EMPTY_FEATURE)}>
            <PlusIcon aria-hidden /> Add feature
          </Button>
        }
      >
        {features.fields.length === 0 && <p className="text-muted-foreground text-sm">No features yet.</p>}
        {features.fields.map((row, i) => {
          const e = errors.features?.[i];
          return (
            <fieldset key={row.id} className="grid gap-4 rounded-lg border p-4">
              <legend className="px-1 text-sm font-medium">Feature {i + 1}</legend>
              <FormField id={`feature-${i}-name`} label="Name" required error={e?.name?.message}>
                <Input
                  id={`feature-${i}-name`}
                  aria-invalid={!!e?.name}
                  {...register(`features.${i}.name`, { required: "Enter a name or remove the feature." })}
                />
              </FormField>
              <FormField id={`feature-${i}-description`} label="Description" error={e?.description?.message}>
                <Textarea id={`feature-${i}-description`} rows={2} {...register(`features.${i}.description`)} />
              </FormField>
              <div className="flex justify-end">
                <Button type="button" variant="ghost" size="sm" onClick={() => features.remove(i)}>
                  <Trash2Icon aria-hidden /> Remove feature
                </Button>
              </div>
            </fieldset>
          );
        })}
      </FormSection>

      <FormSection
        title="Challenges"
        description="Hard problems you solved. Interviewers love these."
        action={
          <Button type="button" variant="outline" size="sm" onClick={() => challenges.append(EMPTY_CHALLENGE)}>
            <PlusIcon aria-hidden /> Add challenge
          </Button>
        }
      >
        {challenges.fields.length === 0 && <p className="text-muted-foreground text-sm">No challenges yet.</p>}
        {challenges.fields.map((row, i) => {
          const e = errors.challenges?.[i];
          return (
            <fieldset key={row.id} className="grid gap-4 rounded-lg border p-4">
              <legend className="px-1 text-sm font-medium">Challenge {i + 1}</legend>
              <FormField id={`challenge-${i}-challenge`} label="Challenge" required error={e?.challenge?.message}>
                <Input
                  id={`challenge-${i}-challenge`}
                  aria-invalid={!!e?.challenge}
                  {...register(`challenges.${i}.challenge`, { required: "Describe the challenge or remove it." })}
                />
              </FormField>
              <div className="grid gap-4 sm:grid-cols-2">
                <FormField id={`challenge-${i}-solution`} label="Solution" error={e?.solution?.message}>
                  <Textarea id={`challenge-${i}-solution`} rows={2} {...register(`challenges.${i}.solution`)} />
                </FormField>
                <FormField id={`challenge-${i}-outcome`} label="Outcome" error={e?.outcome?.message}>
                  <Textarea id={`challenge-${i}-outcome`} rows={2} {...register(`challenges.${i}.outcome`)} />
                </FormField>
              </div>
              <div className="flex justify-end">
                <Button type="button" variant="ghost" size="sm" onClick={() => challenges.remove(i)}>
                  <Trash2Icon aria-hidden /> Remove challenge
                </Button>
              </div>
            </fieldset>
          );
        })}
      </FormSection>

      <SaveBar
        dirty={isDirty}
        saving={isSubmitting}
        onDiscard={() => reset()}
        submitLabel={mode === "create" ? "Create project" : "Save changes"}
      />
    </form>
  );
}
