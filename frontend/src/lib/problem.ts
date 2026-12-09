/** RFC 9457 problem details, as every API error is returned. */
export type Problem = {
  type?: string;
  title?: string;
  status?: number;
  detail?: string;
  errors?: Record<string, string[]>;
  current_state?: string;
};

/** The stable error code: the last path segment of `type`, e.g. "invalid-transition". */
export function problemCode(problem: Problem | undefined | null): string {
  return problem?.type?.split("/").filter(Boolean).pop() ?? "error";
}

const messages: Record<string, { title: string; detail?: string }> = {
  forbidden: { title: "You can't do that here", detail: "Your role in this gym doesn't allow it." },
  "not-found": {
    title: "Not found",
    detail: "It may have been removed, or it belongs to another gym.",
  },
  "gym-not-found": { title: "Gym not found", detail: "Check the address and try again." },
  "not-authenticated": { title: "Please sign in again", detail: "Your session has ended." },
  "authentication-failed": { title: "Please sign in again", detail: "Your session has ended." },
  "invalid-transition": {
    title: "That change isn't possible any more",
    detail: "Someone may have changed it first. Refresh the page to see its current state.",
  },
  "rate-limited": { title: "Too many requests", detail: "Wait a moment and try again." },
};

/** Words to show a person for an API error. Falls back to the API's own title and detail. */
export function problemMessage(problem: Problem | undefined | null): {
  title: string;
  detail?: string;
} {
  const known = messages[problemCode(problem)];
  if (known) return known;
  return {
    title: problem?.title ?? "Something went wrong",
    detail: problem?.detail ?? "Try again. If it keeps happening, contact the platform team.",
  };
}
