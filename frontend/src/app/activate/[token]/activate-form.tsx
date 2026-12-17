"use client";

import { type FormEvent, useState, useTransition } from "react";

import { Button, buttonClasses } from "@/components/ui/button";
import { TextField } from "@/components/ui/field";
import { Heading } from "@/components/ui/primitives";
import { ProblemNotice } from "@/components/ui/problem-notice";
import { MIN_PASSWORD_LENGTH, passwordProblem } from "@/lib/onboarding";
import { type Problem, problemCode } from "@/lib/problem";

import { acceptInvitation } from "./actions";

export function ActivateForm({
  token,
  username,
  gymName,
  signIn,
}: {
  token: string;
  username: string;
  gymName: string;
  signIn: string;
}) {
  const [password, setPassword] = useState("");
  const [repeat, setRepeat] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [problem, setProblem] = useState<Problem | null>(null);
  const [done, setDone] = useState(false);
  const [pending, startTransition] = useTransition();

  function submit(event: FormEvent) {
    event.preventDefault();
    const found = passwordProblem(password, repeat, username);
    setError(found);
    setProblem(null);
    if (found) return;
    startTransition(async () => {
      const result = await acceptInvitation(token, password);
      if (result.ok) {
        setDone(true);
        return;
      }
      if (problemCode(result.problem) === "password-rejected") {
        setError(result.problem.detail ?? "Choose a different password.");
      } else {
        setProblem(result.problem);
      }
    });
  }

  if (done) {
    return (
      <div role="status" className="flex flex-col gap-4 border-t border-line pt-5">
        <Heading as="h2" size="card">
          You&apos;re all set
        </Heading>
        <p className="m-0 leading-relaxed text-ink-soft">
          Your password is saved. Sign in to {gymName} as{" "}
          <span className="font-mono text-ink">{username}</span>.
        </p>
        <a href={signIn} className={buttonClasses("primary") + " self-start"}>
          Sign in
        </a>
      </div>
    );
  }

  return (
    <form noValidate onSubmit={submit} className="flex flex-col gap-4">
      {/* Lets password managers save the username with the new password. */}
      <input type="hidden" name="username" autoComplete="username" value={username} />
      <TextField
        id="new-password"
        label="New password"
        type="password"
        autoComplete="new-password"
        value={password}
        onChange={(e) => setPassword(e.target.value)}
        hint={`At least ${MIN_PASSWORD_LENGTH} characters, and not your username.`}
        aria-invalid={!!error}
      />
      <TextField
        id="repeat-password"
        label="Type it again"
        type="password"
        autoComplete="new-password"
        value={repeat}
        onChange={(e) => setRepeat(e.target.value)}
        aria-invalid={!!error}
        aria-describedby={error ? "password-error" : undefined}
      />
      {error && (
        <p id="password-error" role="alert" className="m-0 text-sm font-semibold text-red-soft">
          {error}
        </p>
      )}
      {problem && <ProblemNotice problem={problem} />}
      <Button type="submit" size="lg" disabled={pending} className="self-start">
        {pending ? "Saving…" : "Set password"}
      </Button>
    </form>
  );
}
