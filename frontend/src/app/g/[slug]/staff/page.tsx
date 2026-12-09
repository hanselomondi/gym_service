import type { Metadata } from "next";

import { Card, EmptyState, Eyebrow, Heading } from "@/components/ui/primitives";

export const metadata: Metadata = { title: "My week" };

/** Instructor and staff home. The week grid and clock-in card arrive with phases F2 and F4. */
export default function StaffHome() {
  return (
    <>
      <div className="flex flex-col gap-2.5">
        <Eyebrow>Your schedule</Eyebrow>
        <Heading as="h1" size="page">
          My week
        </Heading>
      </div>
      <Card className="p-8">
        <EmptyState title="No classes or shifts yet">
          When the gym admin adds your classes and shifts, they appear here as a week view.
        </EmptyState>
      </Card>
    </>
  );
}
