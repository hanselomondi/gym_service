import Link from "next/link";

import { cn } from "@/components/ui/cn";

/**
 * The gym's name as a wordmark: the first word in ink, the rest in lime
 * ("Ironworks Gym" -> IRONWORKS GYM with GYM in lime; one word splits in half).
 */
export function Wordmark({
  name,
  href,
  className,
}: {
  name: string;
  href: string;
  className?: string;
}) {
  const words = name.trim().split(/\s+/);
  const [first, rest] =
    words.length > 1
      ? [words[0], words.slice(1).join(" ")]
      : [name.slice(0, Math.ceil(name.length / 2)), name.slice(Math.ceil(name.length / 2))];
  return (
    <Link
      href={href}
      className={cn(
        "font-display text-xl font-black tracking-[-0.01em] text-ink uppercase [font-stretch:125%]",
        className,
      )}
    >
      {first}
      {words.length > 1 && " "}
      <span className="text-lime">{rest}</span>
    </Link>
  );
}
