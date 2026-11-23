import { meterLevel } from "../audio/dsp";

export function LevelMeter({ dbfs, label }: { dbfs: number; label: string }) {
  const level = meterLevel(dbfs);
  return (
    <div
      role="meter"
      aria-label={label}
      aria-valuemin={-60}
      aria-valuemax={0}
      aria-valuenow={Math.round(Math.max(-60, dbfs))}
      className="bg-muted h-2 w-full overflow-hidden rounded-full"
    >
      <div
        className="h-full rounded-full bg-emerald-500 transition-[width] duration-100 dark:bg-emerald-400"
        style={{ width: `${Math.round(level * 100)}%` }}
      />
    </div>
  );
}
