"use client";

import { PlusIcon } from "lucide-react";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";

import { LoadError, LoadingBlock, PageHeader } from "@/components/common/load-states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

import { type ProjectSummary, type ProjectsApi, createProjectsApi } from "../api";

type State = { status: "loading" } | { status: "error"; error: string } | { status: "ready"; data: ProjectSummary[] };

/**
 * Read-only, so unlike the forms it refetches every time it's shown (effects re-run when
 * <Activity> reveals the route). That keeps it fresh after creating, renaming or deleting.
 */
export function ProjectListScreen({ api: injected }: { api?: ProjectsApi }) {
  const api = useMemo(() => injected ?? createProjectsApi(), [injected]);
  const [state, setState] = useState<State>({ status: "loading" });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let active = true;
    api.list().then(
      (data) => active && setState({ status: "ready", data }),
      (err: unknown) =>
        active && setState({ status: "error", error: err instanceof Error ? err.message : String(err) }),
    );
    return () => {
      active = false;
    };
  }, [api, attempt]);

  return (
    <div className="grid gap-6">
      <PageHeader title="Project" description="The project you'll be interviewed about.">
        <Button asChild>
          <Link href="/project/new">
            <PlusIcon aria-hidden /> New project
          </Link>
        </Button>
      </PageHeader>
      {state.status === "loading" && <LoadingBlock />}
      {state.status === "error" && (
        <LoadError message={state.error} onRetry={() => setAttempt((n) => n + 1)} />
      )}
      {state.status === "ready" && state.data.length === 0 && (
        <Card>
          <CardHeader>
            <CardTitle>No project yet</CardTitle>
            <CardDescription>
              Add the project you&apos;ll discuss. Overview, your contribution, architecture and
              challenges matter most.
            </CardDescription>
          </CardHeader>
        </Card>
      )}
      {state.status === "ready" && state.data.length > 0 && (
        <ul className="grid gap-4 md:grid-cols-2" aria-label="Projects">
          {state.data.map((p) => (
            <li key={p.id}>
              <Link href={`/project/${p.id}`} className="block rounded-xl focus-visible:outline-2">
                <Card className="hover:border-foreground/30 h-full transition-colors">
                  <CardHeader>
                    <CardTitle>{p.name}</CardTitle>
                    {p.role && <CardDescription>{p.role}</CardDescription>}
                  </CardHeader>
                  {p.technologies.length > 0 && (
                    <CardContent className="flex flex-wrap gap-1.5">
                      {p.technologies.slice(0, 8).map((t) => (
                        <Badge key={t} variant="secondary">
                          {t}
                        </Badge>
                      ))}
                    </CardContent>
                  )}
                </Card>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
