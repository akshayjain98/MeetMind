"use client";

import { Button } from "@/components/ui/button";

interface SaveBarProps {
  dirty: boolean;
  saving: boolean;
  onDiscard: () => void;
  submitLabel?: string;
}

/** Sticky footer for long forms. Must be rendered inside the <form>. */
export function SaveBar({ dirty, saving, onDiscard, submitLabel = "Save changes" }: SaveBarProps) {
  return (
    <div className="bg-background/95 supports-backdrop-filter:bg-background/80 sticky bottom-0 z-10 -mx-4 border-t px-4 py-3 backdrop-blur">
      <div className="flex items-center justify-end gap-3">
        <span className="text-muted-foreground mr-auto text-sm" aria-live="polite">
          {saving ? "Saving…" : dirty ? "Unsaved changes" : "All changes saved"}
        </span>
        <Button type="button" variant="ghost" disabled={!dirty || saving} onClick={onDiscard}>
          Discard
        </Button>
        <Button type="submit" disabled={saving}>
          {submitLabel}
        </Button>
      </div>
    </div>
  );
}
