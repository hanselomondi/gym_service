"use client";

import { useState } from "react";

import { cn } from "@/components/ui/cn";
import { compactKes, niceMax } from "@/lib/dashboard";

/** How values read; a name rather than a function, so server pages can pass it. */
export type ValueFormat = "kes" | "count";

const FORMATS: Record<ValueFormat, (value: number) => string> = {
  kes: (n) => compactKes(Math.round(n)),
  count: (n) => (Number.isInteger(n) ? String(n) : n.toFixed(1)),
};

export type Series = { key: string; name: string; colour: string };
export type Bar = {
  key: string;
  /** Axis label, e.g. "Nov". */
  label: string;
  /** Tooltip and table label, e.g. "November 2026". */
  long: string;
  values: Record<string, number>;
};

/**
 * Vertical bars, stacked when there is more than one series, in plain HTML.
 *
 * Marks follow the dataviz spec: 4px rounded tops, a 2px surface gap between stacked
 * segments, a recessive grid with one scale. Hovering a bar shows its figures. The
 * picture is hidden from screen readers; the same numbers are in a visually hidden table.
 */
export function BarChart({
  caption,
  series,
  bars,
  format: formatName,
  height = 180,
}: {
  caption: string;
  series: Series[];
  bars: Bar[];
  format: ValueFormat;
  height?: number;
}) {
  const format = FORMATS[formatName];
  const [hovered, setHovered] = useState<number | null>(null);
  const totals = bars.map((bar) => series.reduce((sum, s) => sum + (bar.values[s.key] ?? 0), 0));
  const top = niceMax(Math.max(0, ...totals));
  const stacked = series.length > 1;

  return (
    <figure className="m-0 flex flex-col gap-3">
      {stacked && <Legend series={series} />}
      <div aria-hidden="true" className="flex gap-2.5">
        <div
          className="flex flex-col justify-between text-right font-mono text-[11px] text-faint"
          style={{ height }}
        >
          <span>{format(top)}</span>
          {/* No "2.5 people" on a count scale. */}
          <span>{formatName === "count" && top % 2 ? "" : format(top / 2)}</span>
          <span>0</span>
        </div>
        <div className="relative min-w-0 flex-1">
          <div
            className="pointer-events-none absolute inset-x-0 top-0 flex flex-col justify-between"
            style={{ height }}
          >
            <div className="border-t border-dashed border-line" />
            <div className="border-t border-dashed border-line" />
            <div className="border-t border-line-strong" />
          </div>
          <div className="relative flex items-end gap-[2px]" style={{ height }}>
            {bars.map((bar, i) => (
              <div
                key={bar.key}
                className="relative flex h-full flex-1 cursor-default flex-col justify-end"
                onMouseEnter={() => setHovered(i)}
                onMouseLeave={() => setHovered(null)}
              >
                <div
                  className={cn(
                    "mx-auto flex w-[62%] max-w-9 flex-col-reverse gap-[2px] overflow-hidden rounded-t-[4px] transition-opacity",
                    hovered !== null && hovered !== i && "opacity-60",
                  )}
                  style={{ height: `${(totals[i] / top) * 100}%` }}
                >
                  {series.map((s) => {
                    const value = bar.values[s.key] ?? 0;
                    if (!value) return null;
                    return (
                      <div
                        key={s.key}
                        className="shrink-0"
                        style={{
                          height: `${(value / totals[i]) * 100}%`,
                          minHeight: 2,
                          background: s.colour,
                        }}
                      />
                    );
                  })}
                </div>
                {hovered === i && (
                  <Tooltip
                    bar={bar}
                    series={series}
                    total={totals[i]}
                    format={format}
                    align={i < bars.length / 2 ? "left" : "right"}
                  />
                )}
              </div>
            ))}
          </div>
          <div className="mt-2 flex gap-[2px] font-mono text-[11px] text-faint">
            {bars.map((bar) => (
              // On a phone every other label, so none get cut off.
              <span
                key={bar.key}
                className="flex-1 overflow-hidden text-center whitespace-nowrap max-sm:even:invisible"
              >
                {bar.label}
              </span>
            ))}
          </div>
        </div>
      </div>
      <table className="sr-only">
        <caption>{caption}</caption>
        <thead>
          <tr>
            <th scope="col">Period</th>
            {series.map((s) => (
              <th key={s.key} scope="col">
                {s.name}
              </th>
            ))}
            {stacked && <th scope="col">Total</th>}
          </tr>
        </thead>
        <tbody>
          {bars.map((bar, i) => (
            <tr key={bar.key}>
              <th scope="row">{bar.long}</th>
              {series.map((s) => (
                <td key={s.key}>{format(bar.values[s.key] ?? 0)}</td>
              ))}
              {stacked && <td>{format(totals[i])}</td>}
            </tr>
          ))}
        </tbody>
      </table>
    </figure>
  );
}

export function Legend({ series }: { series: Series[] }) {
  return (
    <ul
      aria-hidden="true"
      className="m-0 flex list-none flex-wrap gap-4 p-0 text-[13px] text-ink-soft"
    >
      {series.map((s) => (
        <li key={s.key} className="inline-flex items-center gap-2">
          <span className="size-2.5 rounded-[3px]" style={{ background: s.colour }} />
          {s.name}
        </li>
      ))}
    </ul>
  );
}

function Tooltip({
  bar,
  series,
  total,
  format,
  align,
}: {
  bar: Bar;
  series: Series[];
  total: number;
  format: (value: number) => string;
  align: "left" | "right";
}) {
  return (
    <div
      className={cn(
        "pointer-events-none absolute bottom-full z-10 mb-2 flex min-w-40 flex-col gap-1.5 rounded-xl border border-line-strong bg-surface-raised px-3.5 py-3 text-[13px] shadow-lg",
        align === "left" ? "left-0" : "right-0",
      )}
    >
      <span className="font-semibold text-ink">{bar.long}</span>
      {series.map((s) => (
        <span key={s.key} className="flex items-center justify-between gap-4 text-ink-soft">
          <span className="inline-flex items-center gap-2">
            <span className="size-2 rounded-[2px]" style={{ background: s.colour }} />
            {s.name}
          </span>
          <span className="font-mono text-ink tabular-nums">{format(bar.values[s.key] ?? 0)}</span>
        </span>
      ))}
      {series.length > 1 && (
        <span className="flex justify-between gap-4 border-t border-line pt-1.5 text-ink-soft">
          Total <span className="font-mono text-ink tabular-nums">{format(total)}</span>
        </span>
      )}
    </div>
  );
}
