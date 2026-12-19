"use client";

import { useState } from "react";

import { cn } from "@/components/ui/cn";
import { type Bucket, bucketLabels, type SignupScale } from "@/lib/dashboard";

import { BarChart } from "./bar-chart";

const SCALES: Array<{ value: SignupScale; label: string }> = [
  { value: "week", label: "Week" },
  { value: "month", label: "Month" },
  { value: "year", label: "Year" },
];

const SERIES = [{ key: "count", name: "New sign-ups", colour: "var(--color-chart-1)" }];

/** New sign-ups per week, month or year; the toggle only changes the grouping. */
export function SignupsChart({ byScale }: { byScale: Record<SignupScale, Bucket[]> }) {
  const [scale, setScale] = useState<SignupScale>("week");
  const bars = byScale[scale].map((bucket) => ({
    key: bucket.start,
    label: bucketLabels(scale, bucket.start).short,
    long: bucketLabels(scale, bucket.start).long,
    values: { count: bucket.count },
  }));

  return (
    <div className="flex flex-col gap-4">
      <div role="group" aria-label="Group sign-ups by" className="flex gap-1.5 self-start">
        {SCALES.map((option) => (
          <button
            key={option.value}
            type="button"
            aria-pressed={scale === option.value}
            onClick={() => setScale(option.value)}
            className={cn(
              "inline-flex min-h-9 items-center rounded-full border-[1.5px] px-3.5 text-[13px] font-semibold",
              scale === option.value
                ? "border-lime bg-lime text-on-lime"
                : "border-line-strong text-ink-soft hover:border-lime hover:text-lime",
            )}
          >
            {option.label}
          </button>
        ))}
      </div>
      <BarChart caption={`New sign-ups by ${scale}`} series={SERIES} bars={bars} format="count" />
    </div>
  );
}
