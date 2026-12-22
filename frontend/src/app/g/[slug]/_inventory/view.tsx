import Link from "next/link";

import { Button } from "@/components/ui/button";
import { cn } from "@/components/ui/cn";
import { Card, Eyebrow } from "@/components/ui/primitives";
import { ProblemNotice } from "@/components/ui/problem-notice";
import { api, type Problem } from "@/lib/api";
import { formatKes } from "@/lib/subscriptions";

import { EquipmentDialog, EquipmentList } from "./equipment-list";
import { StockItemDialog, StockList } from "./stock-list";

/**
 * Inventory for admins and the team: counts at the top, then equipment or stock. Admins add
 * and edit things and record costs; everyone can report problems and record stock.
 */
export async function InventoryView({
  slug,
  base,
  tab,
  isAdmin,
}: {
  slug: string;
  /** This page's path, e.g. "/admin/inventory". */
  base: string;
  tab: "equipment" | "stock";
  isAdmin: boolean;
}) {
  const client = await api(slug);
  const [summary, equipment, stock] = await Promise.all([
    client.GET("/api/v1/equipment/summary/"),
    tab === "equipment" ? client.GET("/api/v1/equipment/") : Promise.resolve(null),
    tab === "stock" ? client.GET("/api/v1/stock-items/") : Promise.resolve(null),
  ]);
  const s = summary.data;
  const list = equipment ?? stock;

  return (
    <>
      {isAdmin && (
        <div className="-mt-2 flex justify-end">
          {tab === "equipment" ? (
            <EquipmentDialog
              slug={slug}
              equipment={null}
              trigger={<Button>Add equipment</Button>}
            />
          ) : (
            <StockItemDialog slug={slug} item={null} trigger={<Button>Add stock item</Button>} />
          )}
        </div>
      )}
      {s && (
        <div className="grid grid-cols-[repeat(auto-fit,minmax(180px,1fr))] gap-4">
          <Card className="flex flex-col gap-2 p-5">
            <Eyebrow>Equipment in service</Eyebrow>
            <span className="display text-[40px]">
              {s.in_service}
              <span className="text-[20px] text-muted">
                {" "}
                / {s.in_service + s.under_maintenance}
              </span>
            </span>
          </Card>
          <Card
            className={cn(
              "flex flex-col gap-2 p-5",
              s.under_maintenance > 0 && "border-amber-edge",
            )}
          >
            <Eyebrow className={s.under_maintenance > 0 ? "text-amber" : undefined}>
              Under maintenance
            </Eyebrow>
            <span className={cn("display text-[40px]", s.under_maintenance > 0 && "text-amber")}>
              {s.under_maintenance}
            </span>
          </Card>
          <Card
            className={cn("flex flex-col gap-2 p-5", s.stock_to_reorder > 0 && "border-red-edge")}
          >
            <Eyebrow className={s.stock_to_reorder > 0 ? "text-red-soft" : undefined}>
              Stock to reorder
            </Eyebrow>
            <span className={cn("display text-[40px]", s.stock_to_reorder > 0 && "text-red-soft")}>
              {s.stock_to_reorder}
            </span>
          </Card>
          {s.repairs_this_month_kes !== null && (
            <Card className="flex flex-col gap-2 p-5">
              <Eyebrow>Repairs this month</Eyebrow>
              <span className="display text-[40px]">
                <span className="text-[20px] text-muted">KES </span>
                {formatKes(s.repairs_this_month_kes)}
              </span>
            </Card>
          )}
        </div>
      )}

      <nav aria-label="Inventory type" className="flex flex-wrap gap-1.5">
        {(["equipment", "stock"] as const).map((t) => (
          <Link
            key={t}
            href={t === "stock" ? `${base}?tab=stock` : base}
            aria-current={t === tab ? "page" : undefined}
            className={cn(
              "inline-flex min-h-11 items-center rounded-full border-[1.5px] px-5 font-display text-[13px] font-extrabold tracking-[0.05em] uppercase [font-stretch:115%]",
              t === tab
                ? "border-lime bg-lime text-on-lime hover:text-on-lime"
                : "border-line-strong text-ink-soft hover:border-lime hover:text-lime",
            )}
          >
            {t === "stock" ? "Stock" : "Equipment"}
          </Link>
        ))}
      </nav>

      {list?.error ? (
        <ProblemNotice problem={list.error as Problem} />
      ) : equipment ? (
        <EquipmentList slug={slug} items={equipment.data ?? []} isAdmin={isAdmin} />
      ) : (
        <StockList slug={slug} items={stock?.data ?? []} isAdmin={isAdmin} />
      )}
    </>
  );
}
