import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { EventCard } from "./event-card";
import { ShareToWhatsApp } from "./share-button";

const hike = {
  title: "Ngong Hills hike",
  description: "Bring water.",
  location: "Ngong Hills",
  starts_at: "2026-12-26T04:00:00Z",
  ends_at: "2026-12-26T10:00:00Z",
  price_kes: 1500,
  spots_left: 3,
  state: "published",
};

describe("EventCard", () => {
  it("shows when, where, price, spots and the description", () => {
    render(
      <EventCard event={hike} showState>
        <button type="button">Go</button>
      </EventCard>,
    );
    const card = screen.getByRole("article", { name: "Ngong Hills hike" });
    for (const text of [
      "Sat 26 Dec · 07:00 – 13:00",
      "Ngong Hills",
      "KES 1,500",
      "3 spots left",
      "Bring water.",
    ]) {
      expect(card).toHaveTextContent(text);
    }
    expect(screen.getByRole("button", { name: "Go" })).toBeInTheDocument();
    expect(screen.queryByText("Published")).not.toBeInTheDocument();
  });

  it("leaves out what an event doesn't have, and marks drafts and cancelled ones", () => {
    const { rerender } = render(
      <EventCard
        event={{
          title: "Challenge",
          starts_at: hike.starts_at,
          ends_at: hike.ends_at,
          price_kes: 0,
          state: "draft",
        }}
        showState
        featured
      />,
    );
    expect(screen.getAllByRole("listitem")).toHaveLength(2);
    expect(screen.getByText("Draft")).toBeInTheDocument();
    expect(screen.getByText("Featured")).toBeInTheDocument();
    rerender(<EventCard event={{ ...hike, state: "cancelled" }} showState />);
    expect(screen.getByText("Cancelled")).toBeInTheDocument();
    rerender(<EventCard event={{ ...hike, state: "cancelled" }} />);
    expect(screen.queryByText("Cancelled")).not.toBeInTheDocument();
  });
});

describe("ShareToWhatsApp", () => {
  it("opens WhatsApp in a new tab with the text filled in", () => {
    render(<ShareToWhatsApp text="Hike on Sat" />);
    const link = screen.getByRole("link", { name: "Share to WhatsApp" });
    expect(link).toHaveAttribute("href", "https://wa.me/?text=Hike%20on%20Sat");
    expect(link).toHaveAttribute("target", "_blank");
  });
});
