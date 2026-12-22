import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ConfirmProvider } from "@/components/ui/confirm-dialog";

const { pathname } = vi.hoisted(() => ({ pathname: { current: "/admin" } }));
vi.mock("next/navigation", () => ({ usePathname: () => pathname.current }));

import { AccountMenu } from "./account-menu";
import { AdminShell } from "./admin-shell";
import { Wordmark } from "./brand";
import { LogoutButton } from "./logout-button";
import { MemberShell } from "./member-shell";
import { NavLinks } from "./nav-links";
import { Skeleton } from "./skeleton";
import { StaffShell } from "./staff-shell";
import { TabLinks } from "./tab-links";

const submit = vi.fn();

beforeEach(() => {
  pathname.current = "/admin";
  vi.spyOn(HTMLFormElement.prototype, "submit").mockImplementation(function (
    this: HTMLFormElement,
  ) {
    submit(this.action, new FormData(this).get("next"));
  });
});

afterEach(() => {
  vi.restoreAllMocks();
  submit.mockReset();
  document.body.querySelectorAll(":scope > form").forEach((form) => form.remove());
});

function withConfirm(ui: React.ReactNode) {
  return render(<ConfirmProvider>{ui}</ConfirmProvider>);
}

describe("Wordmark", () => {
  it("puts the words after the first in lime, or splits one word in half", () => {
    const { rerender } = render(<Wordmark name="Ironworks Gym" href="/admin" />);
    expect(screen.getByRole("link")).toHaveTextContent("Ironworks Gym");
    expect(screen.getByText("Gym")).toHaveClass("text-lime");
    rerender(<Wordmark name="Ironworks" href="/" className="x" />);
    expect(screen.getByRole("link")).toHaveTextContent("Ironworks");
    expect(screen.getByText("orks")).toHaveClass("text-lime");
  });
});

describe("logging out", () => {
  it("asks first; cancelling keeps you signed in", async () => {
    const user = userEvent.setup();
    withConfirm(<LogoutButton next="/" />);
    await user.click(screen.getByRole("button", { name: "Log out" }));
    const dialog = screen.getByRole("dialog", { name: "Log out?" });
    await user.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(submit).not.toHaveBeenCalled();
  });

  it("posts to /logout with where to go next once confirmed", async () => {
    const user = userEvent.setup();
    withConfirm(<LogoutButton next="/after" variant="text" className="x" />);
    await user.click(screen.getByRole("button", { name: "Log out" }));
    const dialog = screen.getByRole("dialog", { name: "Log out?" });
    await user.click(within(dialog).getByRole("button", { name: "Log out" }));
    expect(submit).toHaveBeenCalledWith(expect.stringMatching(/\/logout$/), "/after");
  });

  it("logs out from the member's account menu", async () => {
    const user = userEvent.setup();
    withConfirm(<AccountMenu logoutNext="/" />);
    await user.click(screen.getByRole("button", { name: "Account menu" }));
    await user.click(await screen.findByRole("menuitem", { name: "Log out" }));
    const dialog = await screen.findByRole("dialog", { name: "Log out?" });
    await user.click(within(dialog).getByRole("button", { name: "Log out" }));
    expect(submit).toHaveBeenCalledWith(expect.stringMatching(/\/logout$/), "/");
  });
});

describe("NavLinks", () => {
  const items = [
    { href: "/admin", label: "Dashboard", icon: "dashboard" as const, exact: true },
    {
      href: "/admin/visits",
      label: "Visit requests",
      icon: "visits" as const,
      badge: 3,
      badgeLabel: "new",
    },
    { href: "/admin/people", label: "People", icon: "people" as const, badge: 2 },
    { href: "/admin/plans", label: "Plans", icon: "plans" as const },
  ];

  it("marks the current page, exact or by section, and shows counts", () => {
    pathname.current = "/admin/people/42";
    render(<NavLinks items={items} label="Admin" />);
    const nav = screen.getByRole("navigation", { name: "Admin" });
    expect(within(nav).getByRole("link", { name: /People/ })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(within(nav).getByRole("link", { name: "Dashboard" })).not.toHaveAttribute(
      "aria-current",
    );
    expect(
      within(nav).getByRole("link", { name: /^Visit requests\s*3\s*new$/ }),
    ).toBeInTheDocument();
    expect(within(nav).getByRole("link", { name: /^People\s*2\s*waiting$/ })).toBeInTheDocument();
  });

  it("highlights the home only on its exact path", () => {
    render(<NavLinks items={items} label="Admin" />);
    expect(screen.getByRole("link", { name: "Dashboard" })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: "Plans" })).not.toHaveAttribute("aria-current");
  });
});

describe("TabLinks", () => {
  it("underlines the current tab", () => {
    pathname.current = "/me/classes/1";
    render(
      <TabLinks
        label="Member"
        items={[
          { href: "/me", label: "Home", exact: true },
          { href: "/me/classes", label: "Classes" },
        ]}
      />,
    );
    expect(screen.getByRole("link", { name: "Classes" })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: "Home" })).not.toHaveAttribute("aria-current");
  });

  it("shows a count, called new unless it says what", () => {
    pathname.current = "/me";
    render(<TabLinks label="Member" items={[{ href: "/me/inbox", label: "Inbox", badge: 2 }]} />);
    expect(screen.getByRole("link", { name: /^Inbox\s*2\s*new$/ })).toBeInTheDocument();
  });
});

describe("shells", () => {
  it("admin: sidebar with navigation, the waiting count and Log out", () => {
    withConfirm(
      <AdminShell
        gymName="Ironworks Gym"
        personName="Achieng Otieno"
        roleLabel="Gym admin"
        visitsWaiting={2}
      >
        <p>Page</p>
      </AdminShell>,
    );
    expect(screen.getByRole("navigation", { name: "Admin" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /^Visit requests\s*2/ })).toBeInTheDocument();
    expect(screen.getByRole("main")).toHaveTextContent("Page");
    expect(screen.getByRole("button", { name: "Log out" })).toBeInTheDocument();
  });

  it("admin: no count when nothing is waiting", () => {
    withConfirm(
      <AdminShell gymName="Ironworks Gym" personName="Achieng" roleLabel="Gym admin">
        <p>Page</p>
      </AdminShell>,
    );
    expect(screen.getByRole("link", { name: "Visit requests" })).toBeInTheDocument();
  });

  it("member: tabs and the account menu", () => {
    pathname.current = "/me";
    withConfirm(
      <MemberShell gymName="Ironworks Gym" personName="Wanjiku Kamau">
        <p>Home</p>
      </MemberShell>,
    );
    expect(screen.getByRole("link", { name: "Home" })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: "Inbox" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Account menu" })).toBeInTheDocument();
  });

  it("member: the unread count on Inbox", () => {
    pathname.current = "/me/inbox";
    withConfirm(
      <MemberShell gymName="Ironworks Gym" personName="Wanjiku Kamau" unread={3}>
        <p>Inbox</p>
      </MemberShell>,
    );
    expect(screen.getByRole("link", { name: /^Inbox\s*3\s*unread$/ })).toHaveAttribute(
      "aria-current",
      "page",
    );
  });

  it("staff: the front desk link only for staff", () => {
    const { rerender } = withConfirm(
      <StaffShell gymName="Ironworks Gym" personName="Grace" roleLabel="Staff" frontDesk unread={1}>
        <p>Desk</p>
      </StaffShell>,
    );
    expect(screen.getByRole("link", { name: "Front desk" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /^Inbox\s*1\s*unread$/ })).toBeInTheDocument();
    rerender(
      <ConfirmProvider>
        <StaffShell gymName="Ironworks Gym" personName="Brian" roleLabel="Instructor">
          <p>Week</p>
        </StaffShell>
      </ConfirmProvider>,
    );
    expect(screen.queryByRole("link", { name: "Front desk" })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Inbox" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Log out" })).toBeInTheDocument();
  });
});

describe("Skeleton", () => {
  it("shows a busy placeholder", () => {
    render(<Skeleton lines={2} />);
    expect(screen.getByLabelText("Loading")).toHaveAttribute("aria-busy", "true");
    render(<Skeleton />);
  });
});
