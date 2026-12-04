"use client";

import { Loader2Icon, PencilIcon, PlusIcon, RotateCcwIcon, SparklesIcon, Trash2Icon } from "lucide-react";
import { type FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";

import { FormSection } from "@/components/forms/section";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { splitAnswer } from "@/features/meeting/answer-format";
import { PointText } from "@/features/meeting/components/answer-card";

import { type PrepApi, type PrepState, type PreparedAnswer, createPrepApi, isBusy } from "../api";

export const POLL_INTERVAL_MS = 1500;
const SUGGEST_COUNT = 15;

function message(err: unknown, fallback: string): string {
  return err instanceof Error ? err.message : fallback;
}

/**
 * Likely interview questions with answers written ahead of time. During a meeting, a question that
 * matches one of these gets its answer instantly. Answers are written in the background, so the
 * list polls while anything is being suggested or written.
 */
export function PrepPanel({ projectId, api: injected }: { projectId: string; api?: PrepApi }) {
  const api = useMemo(() => injected ?? createPrepApi(), [injected]);
  const [state, setState] = useState<PrepState | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [question, setQuestion] = useState("");
  const [adding, setAdding] = useState(false);

  const load = useCallback(
    () =>
      api.get(projectId).then(
        (next) => {
          setState(next);
          setLoadError(null);
        },
        (err: unknown) => setLoadError(message(err, "Couldn't load interview prep.")),
      ),
    [api, projectId],
  );

  useEffect(() => {
    void load();
  }, [load]);

  const busy = state ? isBusy(state) : false;
  useEffect(() => {
    if (!busy) return;
    const timer = setTimeout(() => void load(), POLL_INTERVAL_MS);
    return () => clearTimeout(timer);
  }, [busy, state, load]);

  const replace = (item: PreparedAnswer) =>
    setState((s) => s && { ...s, items: s.items.map((i) => (i.id === item.id ? item : i)) });

  async function suggest() {
    try {
      setState(await api.suggest(projectId, SUGGEST_COUNT));
    } catch (err) {
      toast.error(message(err, "Couldn't suggest questions."));
    }
  }

  async function add(event: FormEvent) {
    event.preventDefault();
    if (!question.trim()) return;
    setAdding(true);
    try {
      const item = await api.add(projectId, question);
      setState((s) => s && { ...s, items: [...s.items, item] });
      setQuestion("");
    } catch (err) {
      toast.error(message(err, "Couldn't add the question."));
    } finally {
      setAdding(false);
    }
  }

  async function act(run: () => Promise<PreparedAnswer>, fallback: string) {
    try {
      replace(await run());
    } catch (err) {
      toast.error(message(err, fallback));
    }
  }

  async function remove(item: PreparedAnswer) {
    try {
      await api.remove(projectId, item.id);
      setState((s) => s && { ...s, items: s.items.filter((i) => i.id !== item.id) });
    } catch (err) {
      toast.error(message(err, "Couldn't delete it."));
    }
  }

  const ready = state?.items.filter((i) => i.status === "ready").length ?? 0;

  return (
    <FormSection
      title="Interview prep"
      description="Likely questions with answers written ahead of time. When one comes up in a meeting, its answer appears instantly."
      action={
        <Button type="button" variant="outline" size="sm" disabled={!state || state.suggesting} onClick={() => void suggest()}>
          {state?.suggesting ? <Loader2Icon className="animate-spin" aria-hidden /> : <SparklesIcon aria-hidden />}
          {state?.suggesting ? "Suggesting…" : "Suggest questions"}
        </Button>
      }
    >
      <form onSubmit={(e) => void add(e)} className="flex gap-2">
        <Input
          aria-label="Your own question"
          placeholder="Add a question you expect, e.g. Why did you choose Kafka?"
          value={question}
          maxLength={500}
          onChange={(e) => setQuestion(e.target.value)}
        />
        <Button type="submit" variant="secondary" disabled={adding || question.trim().length < 3}>
          <PlusIcon aria-hidden /> Add
        </Button>
      </form>

      {loadError && <p className="text-destructive text-sm">{loadError}</p>}
      {state?.suggest_error && <p className="text-destructive text-sm">{state.suggest_error}</p>}
      {state && state.items.length === 0 && !state.suggesting && (
        <p className="text-muted-foreground text-sm">
          No prepared answers yet. Suggest questions from your project, or add your own.
        </p>
      )}
      {state && state.items.length > 0 && (
        <>
          <p className="text-muted-foreground text-xs">
            {ready} of {state.items.length} ready
          </p>
          <ul className="divide-y rounded-lg border" aria-label="Prepared answers">
            {state.items.map((item) => (
              <PreparedItem
                key={item.id}
                item={item}
                onSave={(q, a) => act(() => api.update(projectId, item.id, q, a), "Couldn't save.")}
                onRegenerate={() => void act(() => api.regenerate(projectId, item.id), "Couldn't rewrite it.")}
                onDelete={() => void remove(item)}
              />
            ))}
          </ul>
        </>
      )}
    </FormSection>
  );
}

interface PreparedItemProps {
  item: PreparedAnswer;
  onSave(question: string, answer: string): Promise<void>;
  onRegenerate(): void;
  onDelete(): void;
}

function PreparedItem({ item, onSave, onRegenerate, onDelete }: PreparedItemProps) {
  const [editing, setEditing] = useState(false);
  const [question, setQuestion] = useState(item.question);
  const [answer, setAnswer] = useState(item.answer_text);
  const pending = item.status === "pending";
  const { opener, points } = splitAnswer(item.answer_text);

  function startEditing() {
    setQuestion(item.question);
    setAnswer(item.answer_text);
    setEditing(true);
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    await onSave(question, answer);
    setEditing(false);
  }

  if (editing) {
    return (
      <li className="p-3">
        <form onSubmit={(e) => void save(e)} className="grid gap-2" aria-label={`Edit: ${item.question}`}>
          <Input aria-label="Question" value={question} maxLength={500} onChange={(e) => setQuestion(e.target.value)} />
          <Textarea
            aria-label="Answer"
            rows={5}
            value={answer}
            maxLength={4000}
            placeholder="Leave blank to have it written for you."
            onChange={(e) => setAnswer(e.target.value)}
          />
          <p className="text-muted-foreground text-xs">
            First line: what you say first. Then one talking point per line, starting with &ldquo;- &rdquo;.
          </p>
          <div className="flex gap-2">
            <Button type="submit" size="sm" disabled={question.trim().length < 3}>
              Save
            </Button>
            <Button type="button" variant="ghost" size="sm" onClick={() => setEditing(false)}>
              Cancel
            </Button>
          </div>
        </form>
      </li>
    );
  }

  return (
    <li className="grid gap-1 p-3" aria-label={item.question}>
      <div className="flex items-start gap-2">
        <p className="min-w-0 flex-1 text-sm font-medium">{item.question}</p>
        {pending && (
          <Badge variant="outline" className="gap-1">
            <Loader2Icon className="size-3 animate-spin" aria-hidden /> Writing…
          </Badge>
        )}
        {item.status === "failed" && <Badge variant="destructive">Failed</Badge>}
        {item.edited && <Badge variant="secondary">Your answer</Badge>}
        <Button type="button" variant="ghost" size="icon" aria-label={`Edit: ${item.question}`} onClick={startEditing}>
          <PencilIcon aria-hidden />
        </Button>
        <Button
          type="button"
          variant="ghost"
          size="icon"
          aria-label={`Rewrite answer: ${item.question}`}
          disabled={pending}
          onClick={onRegenerate}
        >
          <RotateCcwIcon aria-hidden />
        </Button>
        <Button type="button" variant="ghost" size="icon" aria-label={`Delete: ${item.question}`} onClick={onDelete}>
          <Trash2Icon aria-hidden />
        </Button>
      </div>
      {item.status === "failed" && item.error_message && <p className="text-destructive text-xs">{item.error_message}</p>}
      {opener && <p className="text-muted-foreground text-sm">{opener}</p>}
      {points.length > 0 && (
        <ul className="text-muted-foreground list-disc pl-5 text-sm">
          {points.map((p, i) => (
            <li key={i}>
              <PointText point={p} />
            </li>
          ))}
        </ul>
      )}
      {item.missing_information.length > 0 && (
        <p className="text-xs text-amber-700 dark:text-amber-300">
          Not in your notes: {item.missing_information.join("; ")}
        </p>
      )}
    </li>
  );
}
