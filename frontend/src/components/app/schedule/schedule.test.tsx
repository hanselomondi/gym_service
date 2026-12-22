import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { weekDays } from "@/lib/schedule";

import { Timetable } from "./timetable";
import { blockClasses, ScheduleLegend, WeekGrid } from "./week-grid";

const days = weekDays("2026-12-21"); // Mon 21 – Sun 27 Dec

function at(local: string, minutes = 60) {
  const start = new Date(`${local.replace(" ", "T")}:00+03:00`);
  return {
    starts_at: start.toISOString(),
    ends_at: new Date(+start + minutes * 60_000).toISOString(),
    minutes,
  };
}

const person = { id: "p1", first_name: "Brian", last_name: "Mwangi" };
const strength = {
  id: "a",
  kind: "class",
  name: "Strength",
  state: "scheduled",
  person,
  ...at("2026-12-21 06:00"),
};
const desk = {
  id: "b",
  kind: "shift",
  name: "Front desk",
  state: "scheduled",
  person,
  ...at("2026-12-21 05:00", 480),
};
const boxing = {
  id: "c",
  kind: "class",
  name: "Boxing",
  state: "cancelled",
  person,
  ...at("2026-12-23 07:00"),
};

const hike = {
  id: "d",
  kind: "event",
  name: "Ngong Hills hike",
  state: "published",
  person: { id: "", first_name: "", last_name: "" },
  ...at("2026-12-26 07:00", 360),
};

describe("WeekGrid", () => {
  it("shows each day with its items in time order", () => {
    render(<WeekGrid days={days} today="2026-12-23" items={[strength, desk, boxing, hike]} />);

    const monday = screen.getByRole("region", { name: "Mon 21 Dec" });
    const blocks = within(monday).getAllByRole("listitem");
    expect(blocks.map((b) => b.textContent)).toEqual([
      "05:00 – 13:00Front deskBrian",
      "06:00StrengthBrian",
    ]);
    expect(within(screen.getByRole("region", { name: "Wed 23 Dec" })).getByText("Cancelled"));
    expect(screen.getByText("Wed · Today")).toBeInTheDocument();
    expect(
      within(screen.getByRole("region", { name: "Sat 26 Dec" })).getByRole("listitem"),
    ).toHaveTextContent("07:00Ngong Hills hikeEvent");
    expect(
      within(screen.getByRole("region", { name: "Sun 27 Dec" })).queryAllByRole("listitem"),
    ).toHaveLength(0);
  });

  it("names the person as asked, or renders custom blocks", () => {
    const { rerender } = render(
      <WeekGrid days={days} today="2026-12-01" items={[strength]} who="You" />,
    );
    expect(screen.getByText("You")).toBeInTheDocument();

    rerender(
      <WeekGrid
        days={days}
        today="2026-12-01"
        items={[strength]}
        renderBlock={(item) => <button type="button">Open {item.name}</button>}
      />,
    );
    expect(screen.getByRole("button", { name: "Open Strength" })).toBeInTheDocument();
  });

  it("colours classes, shifts and events differently and fades cancelled ones", () => {
    expect(blockClasses(strength)).toContain("bg-lime");
    expect(blockClasses(desk)).toContain("bg-shift");
    expect(blockClasses(hike)).toContain("bg-blue-deep");
    expect(blockClasses(boxing)).toContain("opacity-45");
  });

  it("has a key", () => {
    const { rerender } = render(<ScheduleLegend />);
    expect(screen.getAllByRole("listitem").map((li) => li.textContent)).toEqual(["Class", "Shift"]);
    rerender(<ScheduleLegend events />);
    expect(screen.getAllByRole("listitem").map((li) => li.textContent)).toEqual([
      "Class",
      "Shift",
      "Event",
    ]);
  });
});

describe("Timetable", () => {
  const classes = [
    {
      id: "a",
      name: "Strength",
      instructor: "Brian",
      state: "scheduled",
      ...at("2026-12-21 06:00"),
    },
    {
      id: "b",
      name: "HIIT",
      instructor: "Brian",
      state: "scheduled",
      ...at("2026-12-23 18:30", 45),
    },
    {
      id: "c",
      name: "Boxing",
      instructor: "Achieng",
      state: "cancelled",
      ...at("2026-12-23 07:00"),
    },
  ];

  it("opens on today and lists that day's classes in order", () => {
    render(<Timetable days={days} today="2026-12-23" classes={classes} />);

    expect(screen.getByRole("tab", { selected: true })).toHaveTextContent("Wed (today)");
    const rows = within(screen.getByRole("tabpanel")).getAllByRole("listitem");
    expect(rows.map((r) => r.textContent)).toEqual([
      "07:00BoxingCancelled1 h",
      "18:30HIITwith Brian45 min",
    ]);
  });

  it("opens on the first day when today isn't in the week, and says when a day is empty", async () => {
    render(<Timetable days={days} today="2026-12-01" classes={classes} />);
    expect(screen.getByRole("tab", { selected: true })).toHaveTextContent("Mon");
    expect(screen.getByRole("tabpanel")).toHaveTextContent("Strength");

    await userEvent.click(screen.getByRole("tab", { name: "Tue" }));
    expect(screen.getByRole("tabpanel")).toHaveTextContent("No classes on Tue 22 Dec.");
  });

  it("moves between days with the arrow keys, wrapping round", async () => {
    render(<Timetable days={days} today="2026-12-21" classes={classes} />);
    const monday = screen.getByRole("tab", { name: /Mon/ });
    monday.focus();

    await userEvent.keyboard("{ArrowLeft}");
    expect(screen.getByRole("tab", { name: "Sun" })).toHaveFocus();
    expect(screen.getByRole("tab", { name: "Sun" })).toHaveAttribute("aria-selected", "true");

    await userEvent.keyboard("{ArrowRight}{ArrowRight}");
    expect(screen.getByRole("tab", { name: "Tue" })).toHaveFocus();

    await userEvent.keyboard("{Enter}a");
    expect(screen.getByRole("tab", { name: "Tue" })).toHaveAttribute("aria-selected", "true");
  });
});
