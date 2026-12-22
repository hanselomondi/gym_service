"use client";

import { type FormEvent, useState, useTransition } from "react";

import { Button } from "@/components/ui/button";
import { cn } from "@/components/ui/cn";
import { useConfirm } from "@/components/ui/confirm-dialog";
import { SelectField, TextField } from "@/components/ui/field";
import { describedBy, Field, FormDialog } from "@/components/ui/form-dialog";
import { Card, EmptyState } from "@/components/ui/primitives";
import { ProblemNotice } from "@/components/ui/problem-notice";
import {
  type ExpenseMethod,
  movementLabel,
  PAID_WITH,
  type StockItem,
  type StockMovement,
  stockBar,
  wholeNumber,
} from "@/lib/inventory";
import { fieldErrorsFrom } from "@/lib/onboarding";
import type { Problem } from "@/lib/problem";
import { formatKes } from "@/lib/subscriptions";
import { timeAgo } from "@/lib/visits";

import { recordCounted, recordReceived, recordUsed, saveStockItem, stockHistory } from "./actions";

type ItemValues = { name: string; unit: string; on_hand: string; reorder_level: string };
type ItemErrors = Partial<Record<keyof ItemValues, string>>;

/** Add a stock item with how many there are now, or edit its name, unit and reorder level. */
export function StockItemDialog({
  slug,
  item,
  trigger,
}: {
  slug: string;
  item: StockItem | null;
  trigger: React.ReactNode;
}) {
  const fresh = (): ItemValues => ({
    name: item?.name ?? "",
    unit: item?.unit ?? "pieces",
    on_hand: "",
    reorder_level: item ? String(item.reorder_level ?? 0) : "",
  });
  const [open, setOpen] = useState(false);
  const [values, setValues] = useState<ItemValues>(fresh);
  const [errors, setErrors] = useState<ItemErrors>({});
  const [problem, setProblem] = useState<Problem | null>(null);
  const [pending, startTransition] = useTransition();

  function set<K extends keyof ItemValues>(key: K, value: ItemValues[K]) {
    setValues((v) => ({ ...v, [key]: value }));
    setErrors((e) => ({ ...e, [key]: undefined }));
  }

  function submit(e: FormEvent) {
    e.preventDefault();
    setProblem(null);
    if (!values.name.trim()) {
      setErrors({ name: "Give it a name." });
      return;
    }
    startTransition(async () => {
      const result = await saveStockItem(slug, item?.id ?? null, {
        name: values.name.trim(),
        unit: values.unit.trim() || "pieces",
        on_hand: wholeNumber(values.on_hand) ?? 0,
        reorder_level: wholeNumber(values.reorder_level) ?? 0,
      });
      if (!result.ok) {
        const fields = fieldErrorsFrom(result.problem.errors) as ItemErrors;
        setErrors(fields);
        if (!Object.keys(fields).length) setProblem(result.problem);
        return;
      }
      setOpen(false);
    });
  }

  return (
    <FormDialog
      open={open}
      onOpenChange={(next) => {
        setOpen(next);
        if (next) {
          setValues(fresh());
          setErrors({});
          setProblem(null);
        }
      }}
      trigger={trigger}
      title={item ? `Edit ${item.name}` : "Add stock item"}
      submitLabel={item ? "Save changes" : "Add item"}
      pending={pending}
      onSubmit={submit}
    >
      <Field id="stock-name" error={errors.name}>
        <TextField
          id="stock-name"
          label="Name"
          placeholder="e.g. Gym towels"
          maxLength={80}
          value={values.name}
          onChange={(e) => set("name", e.target.value)}
          {...describedBy("stock-name", errors.name)}
        />
      </Field>
      <div className={cn("grid gap-4 max-sm:grid-cols-1", item ? "grid-cols-2" : "grid-cols-3")}>
        <TextField
          id="stock-unit"
          label="Counted in"
          placeholder="pieces"
          maxLength={20}
          value={values.unit}
          onChange={(e) => set("unit", e.target.value)}
        />
        {!item && (
          <TextField
            id="stock-on-hand"
            label="On hand now"
            inputMode="numeric"
            value={values.on_hand}
            onChange={(e) => set("on_hand", e.target.value.replace(/[^\d]/g, ""))}
          />
        )}
        <TextField
          id="stock-reorder"
          label="Reorder below"
          inputMode="numeric"
          value={values.reorder_level}
          onChange={(e) => set("reorder_level", e.target.value.replace(/[^\d]/g, ""))}
        />
      </div>
      {problem && <ProblemNotice problem={problem} />}
    </FormDialog>
  );
}

type Kind = "received" | "used" | "counted";

const KIND_TEXT: Record<Kind, { button: string; title: (i: StockItem) => string; submit: string }> =
  {
    received: { button: "+ Received", title: (i) => `${i.name} received`, submit: "Record" },
    used: { button: "− Used", title: (i) => `${i.name} used`, submit: "Record" },
    counted: { button: "Count", title: (i) => `Count ${i.name}`, submit: "Save count" },
  };

/** Record stock received (with its cost, for admins), used, or counted. */
function MovementDialog({
  slug,
  item,
  kind,
  isAdmin,
}: {
  slug: string;
  item: StockItem;
  kind: Kind;
  isAdmin: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [quantity, setQuantity] = useState("");
  const [cost, setCost] = useState("");
  const [paidWith, setPaidWith] = useState<ExpenseMethod>("mpesa");
  const [note, setNote] = useState("");
  const [error, setError] = useState("");
  const [problem, setProblem] = useState<Problem | null>(null);
  const [pending, startTransition] = useTransition();
  const text = KIND_TEXT[kind];
  const amount = wholeNumber(cost);
  const id = `${kind}-${item.id}`;

  function submit(e: FormEvent) {
    e.preventDefault();
    setProblem(null);
    const n = wholeNumber(quantity);
    if (n === null || (kind !== "counted" && n < 1)) {
      setError(kind === "counted" ? "How many are there?" : "How many?");
      return;
    }
    startTransition(async () => {
      const result =
        kind === "received"
          ? await recordReceived(slug, item.id, {
              quantity: n,
              note,
              cost_kes: amount || null,
              paid_with: amount ? paidWith : "",
            })
          : kind === "used"
            ? await recordUsed(slug, item.id, { quantity: n, note })
            : await recordCounted(slug, item.id, { on_hand: n, note });
      if (!result.ok) return setProblem(result.problem);
      setOpen(false);
    });
  }

  return (
    <FormDialog
      open={open}
      onOpenChange={(next) => {
        setOpen(next);
        if (next) {
          setQuantity("");
          setCost("");
          setNote("");
          setError("");
          setProblem(null);
        }
      }}
      trigger={<Button variant="quiet">{text.button}</Button>}
      title={text.title(item)}
      description={`${item.on_hand} ${item.unit} on hand now.`}
      submitLabel={text.submit}
      pending={pending}
      onSubmit={submit}
    >
      <Field id={id} error={error}>
        <TextField
          id={id}
          label={kind === "counted" ? `How many ${item.unit} are there?` : `How many ${item.unit}?`}
          inputMode="numeric"
          value={quantity}
          onChange={(e) => {
            setQuantity(e.target.value.replace(/[^\d]/g, ""));
            setError("");
          }}
          {...describedBy(id, error)}
        />
      </Field>
      {kind === "received" && isAdmin && (
        <div className="grid grid-cols-2 gap-4 max-sm:grid-cols-1">
          <TextField
            id={`${id}-cost`}
            label="What it cost, KES (optional)"
            hint={amount ? `Recorded as a KES ${formatKes(amount)} Supplies expense.` : undefined}
            inputMode="numeric"
            value={cost}
            onChange={(e) => setCost(e.target.value.replace(/[^\d]/g, ""))}
          />
          {amount ? (
            <SelectField
              id={`${id}-paid`}
              label="Paid with"
              value={paidWith}
              onChange={(e) => setPaidWith(e.target.value as ExpenseMethod)}
            >
              {PAID_WITH.map((m) => (
                <option key={m.value} value={m.value}>
                  {m.label}
                </option>
              ))}
            </SelectField>
          ) : null}
        </div>
      )}
      <TextField
        id={`${id}-note`}
        label="Note (optional)"
        maxLength={200}
        value={note}
        onChange={(e) => setNote(e.target.value)}
      />
      {problem && <ProblemNotice problem={problem} />}
    </FormDialog>
  );
}

/** The latest changes to an item, newest first. */
function HistoryDialog({ slug, item }: { slug: string; item: StockItem }) {
  const [open, setOpen] = useState(false);
  const [rows, setRows] = useState<StockMovement[] | null>(null);
  const [problem, setProblem] = useState<Problem | null>(null);
  const [pending, startTransition] = useTransition();

  return (
    <FormDialog
      open={open}
      onOpenChange={(next) => {
        setOpen(next);
        if (next) {
          setRows(null);
          setProblem(null);
          startTransition(async () => {
            const result = await stockHistory(slug, item.id);
            if (result.ok) setRows(result.data);
            else setProblem(result.problem);
          });
        }
      }}
      trigger={<Button variant="quiet">History</Button>}
      title={`${item.name}: history`}
      submitLabel="Close"
      pending={false}
      submitDisabled={pending}
      onSubmit={(e) => {
        e.preventDefault();
        setOpen(false);
      }}
    >
      {problem && <ProblemNotice problem={problem} />}
      {rows === null && !problem ? (
        <p className="m-0 text-sm text-muted">Loading…</p>
      ) : rows && rows.length === 0 ? (
        <p className="m-0 text-sm text-muted">No changes recorded yet.</p>
      ) : (
        <ul className="m-0 flex max-h-[360px] list-none flex-col divide-y divide-line overflow-y-auto p-0">
          {rows?.map((m) => (
            <li key={m.id} className="flex flex-col gap-0.5 py-2.5 text-sm">
              <span className="flex justify-between gap-3">
                <span className="font-medium">{movementLabel(m)}</span>
                <span className="font-mono text-xs text-muted">{m.on_hand_after} after</span>
              </span>
              <span className="text-xs text-faint">
                {timeAgo(m.created_at)}
                {m.by_name && ` · ${m.by_name}`}
                {m.note && ` · ${m.note}`}
              </span>
            </li>
          ))}
        </ul>
      )}
    </FormDialog>
  );
}

function StockAgainButton({
  slug,
  item,
  archive,
}: {
  slug: string;
  item: StockItem;
  archive: boolean;
}) {
  const confirm = useConfirm();
  const [pending, startTransition] = useTransition();
  const [problem, setProblem] = useState<Problem | null>(null);

  async function run() {
    if (archive) {
      const ok = await confirm({
        title: `Stop stocking ${item.name}?`,
        body: "It moves to the bottom of the list and can't be counted until it's stocked again. Its history stays.",
        confirmLabel: "Stop stocking",
      });
      if (!ok) return;
    }
    startTransition(async () => {
      const result = await saveStockItem(slug, item.id, {
        name: item.name,
        on_hand: 0,
        is_active: !archive,
      });
      setProblem(result.ok ? null : result.problem);
    });
  }

  return (
    <>
      <Button variant="quiet" onClick={run} disabled={pending}>
        {archive ? "Stop stocking" : "Stock again"}
      </Button>
      {problem && <ProblemNotice problem={problem} />}
    </>
  );
}

/** Stock with how much is on hand against its reorder level, and what to record. */
export function StockList({
  slug,
  items,
  isAdmin,
}: {
  slug: string;
  items: StockItem[];
  isAdmin: boolean;
}) {
  const active = items.filter((i) => i.is_active !== false);
  const archived = items.filter((i) => i.is_active === false);
  if (items.length === 0) {
    return (
      <Card className="p-8">
        <EmptyState title="No stock items yet">
          {isAdmin
            ? "Add what the gym counts and reorders: towels, disinfectant, chalk."
            : "An admin adds the things the gym counts and reorders here."}
        </EmptyState>
      </Card>
    );
  }
  return (
    <div className="flex flex-col gap-5">
      <Card className="overflow-x-auto px-6 py-2">
        <table className="w-full min-w-[760px] border-collapse text-left text-sm">
          <thead>
            <tr className="border-b border-line font-mono text-[11px] tracking-[0.14em] text-muted uppercase">
              <th className="py-3 pr-4 font-medium">Item</th>
              <th className="py-3 pr-4 font-medium">On hand vs reorder level</th>
              <th className="py-3 font-medium">
                <span className="sr-only">Record</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {active.map((item) => {
              const bar = stockBar(item);
              return (
                <tr key={item.id} className="border-b border-line last:border-b-0">
                  <td className="py-4 pr-4">
                    <span className="flex flex-wrap items-center gap-2.5 font-medium">
                      {item.name}
                      {item.needs_reorder && (
                        <span className="inline-flex h-6 items-center rounded-full border border-red-edge bg-red-deep px-2.5 font-mono text-[10.5px] tracking-[0.08em] text-red-soft uppercase">
                          Reorder
                        </span>
                      )}
                    </span>
                  </td>
                  <td className="py-4 pr-4">
                    <div className="flex min-w-[200px] flex-col gap-1.5">
                      <div className="relative h-2.5 rounded-full bg-line" aria-hidden="true">
                        <div
                          className={cn(
                            "absolute inset-y-0 left-0 rounded-full",
                            item.needs_reorder ? "bg-red" : "bg-lime",
                          )}
                          style={{ width: `${bar.fill}%` }}
                        />
                        {item.reorder_level ? (
                          <div
                            className="absolute -top-1 h-[18px] w-0.5 bg-ink"
                            style={{ left: `${bar.mark}%` }}
                          />
                        ) : null}
                      </div>
                      <span className="font-mono text-xs text-muted">
                        {item.on_hand} {item.unit} on hand · reorder below {item.reorder_level ?? 0}
                      </span>
                    </div>
                  </td>
                  <td className="py-4">
                    <div className="flex flex-wrap justify-end gap-1.5">
                      <MovementDialog slug={slug} item={item} kind="received" isAdmin={isAdmin} />
                      <MovementDialog slug={slug} item={item} kind="used" isAdmin={isAdmin} />
                      <MovementDialog slug={slug} item={item} kind="counted" isAdmin={isAdmin} />
                      <HistoryDialog slug={slug} item={item} />
                      {isAdmin && (
                        <>
                          <StockItemDialog
                            slug={slug}
                            item={item}
                            trigger={<Button variant="quiet">Edit</Button>}
                          />
                          <StockAgainButton slug={slug} item={item} archive />
                        </>
                      )}
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </Card>
      {archived.length > 0 && (
        <section aria-labelledby="archived-heading" className="flex flex-col gap-2.5">
          <h2 id="archived-heading" className="m-0 text-sm font-semibold text-ink-soft">
            No longer stocked
          </h2>
          <Card className="divide-y divide-line">
            {archived.map((item) => (
              <div
                key={item.id}
                className="flex flex-wrap items-center justify-between gap-3 px-6 py-3 text-sm"
              >
                <span className="text-ink-soft">{item.name}</span>
                <span className="flex gap-1.5">
                  <HistoryDialog slug={slug} item={item} />
                  {isAdmin && <StockAgainButton slug={slug} item={item} archive={false} />}
                </span>
              </div>
            ))}
          </Card>
        </section>
      )}
    </div>
  );
}
