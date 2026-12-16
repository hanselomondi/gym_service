import Link from "next/link";
import type { ComponentProps } from "react";

import { cn } from "./cn";

export type ButtonVariant = "primary" | "ghost" | "danger" | "light" | "quiet";
export type ButtonSize = "md" | "lg";

const base =
  "inline-flex items-center justify-center gap-2 rounded-full font-display font-extrabold uppercase tracking-[0.05em] [font-stretch:115%] transition-colors disabled:cursor-not-allowed disabled:opacity-50";

const variants: Record<ButtonVariant, string> = {
  // Text colour is set on hover too, so no inherited link colour can make it unreadable.
  primary: "bg-lime text-on-lime hover:bg-lime-hover hover:text-on-lime",
  ghost: "border-[1.5px] border-line-strong text-ink hover:border-lime hover:text-lime",
  danger: "bg-red text-on-lime hover:bg-red-soft hover:text-on-lime",
  light: "bg-ink text-on-lime hover:bg-white hover:text-on-lime",
  quiet:
    "border border-line-strong font-sans font-semibold normal-case tracking-normal text-ink-soft [font-stretch:100%] hover:border-lime hover:text-lime",
};

const sizes: Record<ButtonSize, string> = {
  md: "min-h-11 px-5 text-[13px]",
  lg: "min-h-13 px-7 text-sm",
};

export function buttonClasses(variant: ButtonVariant = "primary", size: ButtonSize = "md") {
  return cn(base, variants[variant], sizes[size]);
}

type ButtonProps = ComponentProps<"button"> & { variant?: ButtonVariant; size?: ButtonSize };

export function Button({
  variant = "primary",
  size = "md",
  className,
  type = "button",
  ...props
}: ButtonProps) {
  return <button type={type} className={cn(buttonClasses(variant, size), className)} {...props} />;
}

type ButtonLinkProps = ComponentProps<typeof Link> & { variant?: ButtonVariant; size?: ButtonSize };

/**
 * A button-styled plain `<a>` that loads the page normally instead of through the client
 * router. Use it for links into the sign-in flow (`/login`, `/g/<slug>/enter`): those
 * redirect to Keycloak, and the router's background fetches (prefetch and client-side
 * navigation) can't follow a redirect to another site, which shows up as a CORS error.
 */
export function ButtonAnchor({
  variant = "primary",
  size = "md",
  className,
  ...props
}: ComponentProps<"a"> & { variant?: ButtonVariant; size?: ButtonSize }) {
  return <a className={cn(buttonClasses(variant, size), className)} {...props} />;
}

export function ButtonLink({
  variant = "primary",
  size = "md",
  className,
  ...props
}: ButtonLinkProps) {
  return <Link className={cn(buttonClasses(variant, size), className)} {...props} />;
}
