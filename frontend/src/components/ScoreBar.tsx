/**
 * A horizontal 0–100 score bar with a color band and a big number — a review aid that reads
 * at a glance. The band mirrors the score tones used elsewhere (compare page): emerald ≥ 70,
 * amber ≥ 45, red below. A null score is the "nothing yet" state: a muted empty track and a
 * dash instead of a number, never a misleading 0.
 *
 * The fill transitions, so when the value moves the bar animates up or down rather than
 * jumping — which is the point of showing it live.
 */
export default function ScoreBar({
  score,
  label,
  sublabel,
  caption,
}: {
  score: number | null;
  label: string;
  /** Small text under the label, e.g. how many items the score averages. */
  sublabel?: string;
  /** Full-width note under the bar, e.g. what the number means / advisory framing. */
  caption?: string;
}) {
  const muted = score == null;
  const pct = Math.max(0, Math.min(100, score ?? 0));
  const tone = muted ? "zinc" : score >= 70 ? "emerald" : score >= 45 ? "amber" : "red";
  const barColor =
    tone === "emerald"
      ? "bg-emerald-500"
      : tone === "amber"
        ? "bg-amber-500"
        : tone === "red"
          ? "bg-red-500"
          : "bg-zinc-300";
  const textColor =
    tone === "emerald"
      ? "text-emerald-700"
      : tone === "amber"
        ? "text-amber-700"
        : tone === "red"
          ? "text-red-700"
          : "text-zinc-400";

  return (
    <div className="rounded-xl border border-zinc-200 bg-white shadow-sm px-4 py-2.5">
      <div className="flex items-center gap-4">
        <div className="shrink-0 min-w-0">
          <p className="text-xs font-semibold text-zinc-700">{label}</p>
          {sublabel ? <p className="text-[11px] text-zinc-400 truncate">{sublabel}</p> : null}
        </div>
        <div className="flex-1 min-w-0">
          <div className="h-2.5 w-full rounded-full bg-zinc-200 overflow-hidden">
            <div
              className={`h-full rounded-full transition-all duration-500 ${barColor}`}
              style={{ width: `${pct}%` }}
            />
          </div>
        </div>
        <div className="shrink-0 flex items-baseline gap-1">
          <span className={`text-2xl font-bold tabular-nums ${textColor}`}>{muted ? "—" : score}</span>
          <span className="text-xs text-zinc-400">/100</span>
        </div>
      </div>
      {caption ? <p className="text-[11px] text-zinc-400 mt-1.5 leading-relaxed">{caption}</p> : null}
    </div>
  );
}
