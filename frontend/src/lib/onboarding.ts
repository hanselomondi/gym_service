/**
 * Rules and wording shared by the onboarding form, the People detail panel and the
 * set-password page. The API checks everything again; these only give quicker feedback.
 */

export type Channel = "sms" | "email";
export type Role = "client" | "instructor" | "staff" | "admin";

export const ROLE_LABEL: Record<Role, string> = {
  client: "Member",
  instructor: "Instructor",
  staff: "Staff",
  admin: "Admin",
};

/** Lower-case, for sentences: "added as a member". */
export const ROLE_WORD: Record<Role, string> = {
  client: "member",
  instructor: "instructor",
  staff: "staff member",
  admin: "admin",
};

export const CHANNEL_LABEL: Record<Channel, string> = { sms: "SMS", email: "email" };

/** Mirrors the Keycloak realm's password policy: length(10) and notUsername. */
export const MIN_PASSWORD_LENGTH = 10;

export type OnboardValues = {
  first_name: string;
  last_name: string;
  phone_number: string;
  email: string;
  role: Role;
  channel: Channel;
};

export type FieldErrors = Partial<Record<keyof OnboardValues, string>>;

/** Checks that need no server: names given, a contact given, and a contact for the channel. */
export function checkOnboardForm(values: OnboardValues): FieldErrors {
  const errors: FieldErrors = {};
  if (!values.first_name.trim()) errors.first_name = "Enter their first name.";
  if (!values.last_name.trim()) errors.last_name = "Enter their last name.";
  const phone = values.phone_number.trim();
  const email = values.email.trim();
  if (!phone && !email) {
    errors.phone_number = "Add a phone number or an email.";
  } else if (values.channel === "sms" && !phone) {
    errors.channel = "Add a phone number to send by SMS, or choose email.";
  } else if (values.channel === "email" && !email) {
    errors.channel = "Add an email to send by email, or choose SMS.";
  }
  return errors;
}

/** The API's field errors (`errors` in the problem body) as one message per field. */
export function fieldErrorsFrom(errors: Record<string, string[]> | undefined): FieldErrors {
  const out: FieldErrors = {};
  for (const [field, messages] of Object.entries(errors ?? {})) {
    if (messages.length) out[field as keyof OnboardValues] = messages[0];
  }
  return out;
}

/** What's wrong with a new password, or null. Keycloak has the final say. */
export function passwordProblem(password: string, repeat: string, username: string): string | null {
  if (password.length < MIN_PASSWORD_LENGTH)
    return `Use at least ${MIN_PASSWORD_LENGTH} characters.`;
  if (password.toLowerCase() === username.toLowerCase())
    return "Don't use your username as your password.";
  if (password !== repeat) return "The two passwords don't match.";
  return null;
}

const when = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  hour: "2-digit",
  minute: "2-digit",
  hour12: false,
  // Every gym is in Kenya for now. Switch to the gym's own timezone once there are others.
  timeZone: "Africa/Nairobi",
});

/** "17 Dec, 14:05" in gym time. */
export function formatWhen(iso: string): string {
  return when.format(new Date(iso));
}

/** One line on where a link went: "SMS to +254712345678". */
export function deliveryLine(channel: Channel, recipient: string): string {
  return `${channel === "sms" ? "SMS" : "Email"} to ${recipient}`;
}

/** "Achieng Atieno Otieno" → first "Achieng", last "Atieno Otieno". */
export function splitName(name: string): { first_name: string; last_name: string } {
  const [first = "", ...rest] = name.trim().split(/\s+/);
  return { first_name: first, last_name: rest.join(" ") };
}
