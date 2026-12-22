import type { Metadata } from "next";
import { Suspense } from "react";

import { Skeleton } from "@/components/app/skeleton";
import { Eyebrow, Heading } from "@/components/ui/primitives";

import { InventoryView } from "../../_inventory/view";

export const metadata: Metadata = { title: "Inventory" };

export default function InventoryPage({
  params,
  searchParams,
}: PageProps<"/g/[slug]/staff/inventory">) {
  return (
    <>
      <div className="flex flex-col gap-2.5">
        <Eyebrow>Equipment and stock</Eyebrow>
        <Heading as="h1" size="page">
          Inventory
        </Heading>
      </div>
      <Suspense fallback={<Skeleton lines={8} />}>
        <Inventory params={params} searchParams={searchParams} />
      </Suspense>
    </>
  );
}

async function Inventory({
  params,
  searchParams,
}: Pick<PageProps<"/g/[slug]/staff/inventory">, "params" | "searchParams">) {
  const [{ slug }, query] = await Promise.all([params, searchParams]);
  return (
    <InventoryView
      slug={slug}
      base="/staff/inventory"
      tab={query.tab === "stock" ? "stock" : "equipment"}
      isAdmin={false}
    />
  );
}
