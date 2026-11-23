"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";

import { FormField } from "@/components/forms/form-field";
import { FormSection } from "@/components/forms/section";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { type ProjectSummary, type ProjectsApi, createProjectsApi } from "@/features/projects/api";

import type { StartOptions } from "../controller";

interface MeetingSetupProps {
  starting: boolean;
  onStart: (options: StartOptions) => void;
  projectsApi?: ProjectsApi;
}

export function MeetingSetup({ starting, onStart, projectsApi }: MeetingSetupProps) {
  const api = useMemo(() => projectsApi ?? createProjectsApi(), [projectsApi]);
  const [projects, setProjects] = useState<ProjectSummary[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [projectId, setProjectId] = useState<string>("");
  const [title, setTitle] = useState("");
  const [mic, setMic] = useState(true);
  const [tab, setTab] = useState(true);

  // Refetch on every show: projects may have been added or renamed meanwhile.
  useEffect(() => {
    api.list().then(
      (list) => {
        setProjects(list);
        setProjectId((current) => (list.some((p) => p.id === current) ? current : (list[0]?.id ?? "")));
      },
      (err: unknown) => setLoadError(err instanceof Error ? err.message : String(err)),
    );
  }, [api]);

  if (loadError) return <p className="text-destructive text-sm">{loadError}</p>;
  if (projects && projects.length === 0) {
    return (
      <FormSection title="Start a meeting" description="You need a project first.">
        <Button asChild className="justify-self-start">
          <Link href="/project/new">Create your project</Link>
        </Button>
      </FormSection>
    );
  }

  const project = projects?.find((p) => p.id === projectId);
  const canStart = !!project && (mic || tab) && !starting;

  return (
    <FormSection
      title="Start a meeting"
      description="Answers will be grounded in your profile and the selected project."
    >
      <form
        className="grid gap-5"
        onSubmit={(e) => {
          e.preventDefault();
          if (!canStart || !project) return;
          onStart({
            projectId: project.id,
            projectName: project.name,
            title: title.trim() || null,
            sources: { microphone: mic, tab },
          });
        }}
      >
        <div className="grid gap-4 sm:grid-cols-2">
          <FormField id="meeting-project" label="Project">
            <Select value={projectId} onValueChange={setProjectId} disabled={!projects}>
              <SelectTrigger id="meeting-project" className="w-full">
                <SelectValue placeholder={projects ? "Choose a project" : "Loading…"} />
              </SelectTrigger>
              <SelectContent>
                {projects?.map((p) => (
                  <SelectItem key={p.id} value={p.id}>
                    {p.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </FormField>
          <FormField id="meeting-title" label="Title" hint="Optional, e.g. Acme – system design round">
            <Input id="meeting-title" value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} />
          </FormField>
        </div>

        <fieldset className="grid gap-3">
          <legend className="mb-1 text-sm font-medium">Audio sources</legend>
          <div className="flex items-start gap-3">
            <Switch id="source-tab" checked={tab} onCheckedChange={setTab} />
            <div className="grid gap-0.5">
              <Label htmlFor="source-tab">Meeting tab audio (interviewer)</Label>
              <p className="text-muted-foreground text-sm">
                You&apos;ll pick the browser tab running the meeting. Turn on &ldquo;Share tab audio&rdquo;.
              </p>
            </div>
          </div>
          <div className="flex items-start gap-3">
            <Switch id="source-mic" checked={mic} onCheckedChange={setMic} />
            <div className="grid gap-0.5">
              <Label htmlFor="source-mic">Microphone (you)</Label>
              <p className="text-muted-foreground text-sm">Helps the copilot follow follow-up questions.</p>
            </div>
          </div>
        </fieldset>

        <Button type="submit" disabled={!canStart} className="justify-self-start">
          {starting ? "Starting…" : "Start meeting"}
        </Button>
      </form>
    </FormSection>
  );
}
