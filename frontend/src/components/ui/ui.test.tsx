import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";

import { Button, ButtonAnchor, ButtonLink } from "./button";
import { SelectField, TextAreaField, TextField } from "./field";
import { describedBy, Field, FieldError, FormDialog } from "./form-dialog";
import {
  Card,
  EmptyState,
  Eyebrow,
  Heading,
  Initials,
  KeyValue,
  PhotoPlaceholder,
} from "./primitives";
import { ProblemNotice } from "./problem-notice";
import { StatusPill } from "./status-pill";

describe("buttons", () => {
  it("renders a button that defaults to type=button, and link-styled buttons", () => {
    render(
      <>
        <Button>Save</Button>
        <Button type="submit" variant="danger" size="lg">
          Delete
        </Button>
        <ButtonAnchor href="/login">Sign in</ButtonAnchor>
        <ButtonLink href="/admin" variant="ghost" size="lg">
          Admin
        </ButtonLink>
      </>,
    );
    expect(screen.getByRole("button", { name: "Save" })).toHaveAttribute("type", "button");
    expect(screen.getByRole("button", { name: "Delete" })).toHaveAttribute("type", "submit");
    expect(screen.getByRole("link", { name: "Sign in" })).toHaveAttribute("href", "/login");
    expect(screen.getByRole("link", { name: "Admin" })).toHaveAttribute("href", "/admin");
  });
});

describe("fields", () => {
  it("ties labels to their controls and shows hints", () => {
    render(
      <>
        <TextField id="name" label="Name" hint="As on their ID" />
        <TextField id="email" label="Email" />
        <SelectField id="role" label="Role">
          <option value="client">Member</option>
        </SelectField>
        <TextAreaField id="about" label="About" defaultValue="Bring water." />
      </>,
    );
    expect(screen.getByLabelText("About")).toHaveValue("Bring water.");
    expect(screen.getByLabelText("Name")).toBeInTheDocument();
    expect(screen.getByText("As on their ID")).toBeInTheDocument();
    expect(screen.getByLabelText("Email")).toBeInTheDocument();
    expect(screen.getByLabelText("Role")).toHaveValue("client");
  });

  it("shows a field's error and links it to the control", () => {
    render(
      <>
        <Field id="phone" error="Not a phone number.">
          <input aria-label="Phone" {...describedBy("phone", "Not a phone number.")} />
        </Field>
        <Field id="ok">
          <input aria-label="OK" {...describedBy("ok")} />
        </Field>
        <FieldError id="x">Something</FieldError>
      </>,
    );
    expect(screen.getByLabelText("Phone")).toHaveAccessibleDescription("Not a phone number.");
    expect(screen.getByLabelText("Phone")).toBeInvalid();
    expect(screen.getByLabelText("OK")).not.toHaveAttribute("aria-describedby");
    expect(screen.getByLabelText("OK")).toBeValid();
    expect(screen.getByText("Something")).toHaveAttribute("id", "x");
  });
});

function DialogHarness({
  pending = false,
  description,
  onSubmit = (e) => e.preventDefault(),
  ...rest
}: Partial<Parameters<typeof FormDialog>[0]>) {
  const [open, setOpen] = useState(false);
  return (
    <FormDialog
      open={open}
      onOpenChange={setOpen}
      trigger={<Button>Open</Button>}
      title="Add plan"
      description={description}
      submitLabel="Save plan"
      pending={pending}
      onSubmit={onSubmit}
      {...rest}
    >
      <TextField id="plan" label="Plan name" />
    </FormDialog>
  );
}

describe("FormDialog", () => {
  it("opens from its trigger, submits, and closes with Cancel", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn((e: React.FormEvent) => e.preventDefault());
    render(<DialogHarness description="Members see this." onSubmit={onSubmit} wide />);

    await user.click(screen.getByRole("button", { name: "Open" }));
    const dialog = screen.getByRole("dialog", { name: "Add plan" });
    expect(dialog).toHaveAccessibleDescription("Members see this.");
    await user.click(screen.getByRole("button", { name: "Save plan" }));
    expect(onSubmit).toHaveBeenCalledOnce();

    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("can't be closed while pending, and says it's working", async () => {
    const user = userEvent.setup();
    const onOpenChange = vi.fn();
    render(
      <FormDialog
        open
        onOpenChange={onOpenChange}
        title="Add plan"
        submitLabel="Save plan"
        pendingLabel="Saving plan…"
        pending
        onSubmit={vi.fn()}
      >
        <p>Fields</p>
      </FormDialog>,
    );
    expect(screen.getByRole("button", { name: "Saving plan…" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Cancel" })).toBeDisabled();
    await user.keyboard("{Escape}");
    expect(onOpenChange).not.toHaveBeenCalled();
    expect(screen.getByRole("dialog")).toBeInTheDocument();
  });

  it("still opens while the last save's refresh is pending", async () => {
    const user = userEvent.setup();
    render(<DialogHarness pending />);
    await user.click(screen.getByRole("button", { name: "Open" }));
    expect(screen.getByRole("dialog", { name: "Add plan" })).toBeInTheDocument();
  });

  it("uses a default pending label and can disable only submit", () => {
    const { rerender } = render(
      <FormDialog open onOpenChange={vi.fn()} title="T" submitLabel="Go" pending onSubmit={vi.fn()}>
        <p>x</p>
      </FormDialog>,
    );
    expect(screen.getByRole("button", { name: "Saving…" })).toBeDisabled();
    rerender(
      <FormDialog
        open
        onOpenChange={vi.fn()}
        title="T"
        submitLabel="Go"
        pending={false}
        submitDisabled
        onSubmit={vi.fn()}
      >
        <p>x</p>
      </FormDialog>,
    );
    expect(screen.getByRole("button", { name: "Go" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Cancel" })).toBeEnabled();
  });
});

describe("primitives", () => {
  it("renders cards, headings, key-values, placeholders and empty states", () => {
    render(
      <Card>
        <Eyebrow>Plans</Eyebrow>
        <Heading>Card title</Heading>
        <Heading as="h1" size="page">
          Page title
        </Heading>
        <KeyValue items={[["Phone", "0712 345 678"]]} />
        <PhotoPlaceholder label="Gym floor">
          <span>inside</span>
        </PhotoPlaceholder>
        <PhotoPlaceholder label="Empty" />
        <EmptyState title="No plans yet">Add one.</EmptyState>
        <EmptyState title="Nothing" />
      </Card>,
    );
    expect(screen.getByRole("heading", { level: 2, name: "Card title" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1, name: "Page title" })).toBeInTheDocument();
    expect(screen.getByRole("term")).toHaveTextContent("Phone");
    expect(screen.getByRole("definition")).toHaveTextContent("0712 345 678");
    expect(screen.getByText("Photo · Gym floor")).toBeInTheDocument();
    expect(screen.getByText("inside")).toBeInTheDocument();
    expect(screen.getByText("Add one.")).toBeInTheDocument();
    expect(screen.getByText("Nothing")).toBeInTheDocument();
  });

  it("shows up to two initials, or ? for no name", () => {
    const { container } = render(
      <>
        <Initials name="achieng atieno otieno" />
        <Initials name="  " size="lg" />
      </>,
    );
    const spans = container.querySelectorAll("span[aria-hidden]");
    expect(spans[0]).toHaveTextContent("AA");
    expect(spans[1]).toHaveTextContent("?");
  });
});

describe("ProblemNotice", () => {
  it("shows the friendly title and what to do", () => {
    render(<ProblemNotice problem={{ type: "/errors/forbidden", status: 403 }} />);
    expect(screen.getByRole("alert")).toHaveTextContent("You can't do that here");
    expect(screen.getByRole("alert")).toHaveTextContent("Your role in this gym doesn't allow it.");
  });

  it("shows only a title when there is no detail", () => {
    render(<ProblemNotice problem={{ title: "Broken", detail: "" }} />);
    expect(screen.getByRole("alert").querySelectorAll("p")).toHaveLength(1);
  });
});

describe("StatusPill", () => {
  it("labels a state, or uses the given tone and label", () => {
    render(
      <>
        <StatusPill state="pending_payment" />
        <StatusPill state="something_new" />
        <StatusPill tone="bad" label="Overdue" />
        <StatusPill />
      </>,
    );
    expect(screen.getByText("Pending payment")).toBeInTheDocument();
    expect(screen.getByText("Something new")).toBeInTheDocument();
    expect(screen.getByText("Overdue")).toBeInTheDocument();
  });
});
