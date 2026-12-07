"use client";

import { GaugeIcon, MessageSquareTextIcon, PictureInPicture2Icon, ZapIcon } from "lucide-react";
import { type ReactNode, useMemo, useRef, useState } from "react";
import { toast } from "sonner";

import { LoadError, LoadingBlock, PageHeader } from "@/components/common/load-states";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { useLoadOnce } from "@/hooks/use-load-once";
import { cn } from "@/lib/utils";

import { type CopilotSettings, type SettingsApi, createSettingsApi } from "../api";
import { publishSettings } from "../store";

interface Choice<T extends string> {
  value: T;
  title: string;
  description: string;
  badge?: string;
  /** A small example of what this choice looks like. */
  preview?: ReactNode;
}

const SPEEDS: Choice<CopilotSettings["answer_speed"]>[] = [
  {
    value: "fastest",
    title: "Fastest",
    description:
      "Starts the answer the moment the interviewer pauses. Uses more AI calls, and now and then answers something that wasn't really a question.",
  },
  {
    value: "balanced",
    title: "Balanced",
    badge: "Recommended",
    description: "Quick, but gives the interviewer a moment if they sound mid-thought.",
  },
  {
    value: "careful",
    title: "Careful",
    description: "Waits until the interviewer has clearly finished. Fewer false starts, a little slower.",
  },
];

const STYLES: Choice<CopilotSettings["answer_style"]>[] = [
  {
    value: "script",
    title: "Read aloud",
    badge: "Recommended",
    description: "Full sentences you can read out word for word, one per line.",
    preview: (
      <>
        <span className="block font-semibold">We built the ledger on Postgres.</span>
        <span className="block">The main reason was that we needed strong consistency for payments.</span>
        <span className="block">So every transfer is written as two entries in one transaction.</span>
      </>
    ),
  },
  {
    value: "points",
    title: "Talking points",
    description: "A first sentence, then short bullet points to put in your own words.",
    preview: (
      <>
        <span className="block font-semibold">We built the ledger on Postgres.</span>
        <span className="block">• Strong consistency for payments</span>
        <span className="block">• Double-entry, one transaction per transfer</span>
      </>
    ),
  },
];

const TEXT_SIZES: Choice<CopilotSettings["mini_text_size"]>[] = [
  { value: "normal", title: "Normal", description: "Fits the most text." },
  { value: "large", title: "Large", badge: "Recommended", description: "Easy to read at a glance." },
  { value: "huge", title: "Huge", description: "For a small window or a far-away screen." },
];

export function SettingsScreen({ api: injected }: { api?: SettingsApi }) {
  const api = useMemo(() => injected ?? createSettingsApi(), [injected]);
  const state = useLoadOnce(() => api.get());

  return (
    <div className="grid gap-6">
      <PageHeader
        title="Settings"
        description="Choose how MeetMind answers during an interview. Changes save as soon as you pick them."
      />
      {state.status === "loading" && <LoadingBlock />}
      {state.status === "error" && <LoadError message={state.error} onRetry={state.reload} />}
      {state.status === "ready" && <SettingsForm initial={state.data} api={api} />}
    </div>
  );
}

function SettingsForm({ initial, api }: { initial: CopilotSettings; api: SettingsApi }) {
  const [settings, setSettings] = useState(initial);
  // Saves go out one at a time, each with only the setting that changed, so quick changes can't
  // overtake or undo each other. The page shows what the server confirmed plus the changes
  // still on their way; a failed one is dropped and that setting goes back.
  const confirmed = useRef(initial);
  const unsaved = useRef<Partial<CopilotSettings>[]>([]);
  const saving = useRef<Promise<void>>(Promise.resolve());
  const shown = () => Object.assign({}, confirmed.current, ...unsaved.current) as CopilotSettings;

  function change(patch: Partial<CopilotSettings>) {
    unsaved.current.push(patch);
    setSettings(shown()); // show the choice at once
    saving.current = saving.current.then(async () => {
      try {
        confirmed.current = await api.update(patch);
        publishSettings(confirmed.current);
        toast.success("Saved");
      } catch (err) {
        toast.error(err instanceof Error ? err.message : "Couldn't save the setting.");
      } finally {
        unsaved.current.splice(unsaved.current.indexOf(patch), 1);
        setSettings(shown());
      }
    });
  }

  return (
    <div className="grid gap-6">
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <GaugeIcon className="size-4" aria-hidden /> How fast should answers appear?
          </CardTitle>
          <CardDescription>
            After the interviewer stops talking, MeetMind writes down what they said, checks it was a question, and
            starts your answer. Applies from the next meeting you start.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <ChoiceGroup
            label="Answer speed"
            choices={SPEEDS}
            value={settings.answer_speed}
            onChange={(answer_speed) => change({ answer_speed })}
            icon={<ZapIcon className="size-4" aria-hidden />}
          />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <MessageSquareTextIcon className="size-4" aria-hidden /> How should answers be written?
          </CardTitle>
          <CardDescription>Applies from the next meeting you start.</CardDescription>
        </CardHeader>
        <CardContent>
          <ChoiceGroup
            label="Answer style"
            choices={STYLES}
            value={settings.answer_style}
            onChange={(answer_style) => change({ answer_style })}
          />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <PictureInPicture2Icon className="size-4" aria-hidden /> Pop-out window
          </CardTitle>
          <CardDescription>
            The small window that floats on top of your video call (&ldquo;Pop out answers&rdquo; during a
            meeting). Changes show straight away.
          </CardDescription>
        </CardHeader>
        <CardContent className="grid gap-6">
          <ChoiceGroup
            label="Answer text size"
            choices={TEXT_SIZES}
            value={settings.mini_text_size}
            onChange={(mini_text_size) => change({ mini_text_size })}
            compact
          />
          <div className="flex items-start justify-between gap-4 rounded-lg border p-4">
            <div className="grid gap-1">
              <Label htmlFor="show-live-words">Show the interviewer&apos;s words as they speak</Label>
              <p className="text-muted-foreground text-sm">
                So you can see the question being picked up, before the answer arrives.
              </p>
            </div>
            <Switch
              id="show-live-words"
              checked={settings.show_live_words}
              onCheckedChange={(show_live_words) => change({ show_live_words })}
            />
          </div>
        </CardContent>
      </Card>
    </div>
  );
}

/** Big, clickable option tiles: easier to scan than a dropdown, and they can show an example. */
function ChoiceGroup<T extends string>({
  label,
  choices,
  value,
  onChange,
  icon,
  compact = false,
}: {
  label: string;
  choices: Choice<T>[];
  value: T;
  onChange: (value: T) => void;
  icon?: ReactNode;
  compact?: boolean;
}) {
  return (
    <div
      role="radiogroup"
      aria-label={label}
      className={cn("grid gap-3", compact ? "sm:grid-cols-3" : "md:grid-cols-[repeat(auto-fit,minmax(12rem,1fr))]")}
    >
      {compact && <p className="text-sm font-medium sm:col-span-3">{label}</p>}
      {choices.map((choice) => {
        const selected = choice.value === value;
        return (
          <button
            key={choice.value}
            type="button"
            role="radio"
            aria-checked={selected}
            onClick={() => !selected && onChange(choice.value)}
            className={cn(
              "focus-visible:ring-ring/50 grid content-start gap-2 rounded-lg border p-4 text-left transition-colors outline-none focus-visible:ring-3",
              selected ? "border-primary bg-primary/5 ring-primary ring-1" : "hover:bg-accent/50",
            )}
          >
            <span className="flex items-center gap-2 font-medium">
              <span
                className={cn(
                  "grid size-4 shrink-0 place-items-center rounded-full border",
                  selected && "border-primary bg-primary",
                )}
                aria-hidden
              >
                {selected && <span className="bg-primary-foreground size-1.5 rounded-full" />}
              </span>
              {choice.value === "fastest" && icon}
              {choice.title}
              {choice.badge && (
                <Badge variant="secondary" className="ml-auto">
                  {choice.badge}
                </Badge>
              )}
            </span>
            <span className="text-muted-foreground text-sm">{choice.description}</span>
            {choice.preview && (
              <span className="bg-muted/50 grid gap-1 rounded-md border p-3 text-sm" aria-hidden>
                {choice.preview}
              </span>
            )}
          </button>
        );
      })}
    </div>
  );
}
