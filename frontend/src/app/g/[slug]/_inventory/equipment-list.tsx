"use client";

import { type FormEvent, useState, useTransition } from "react";

import { Button } from "@/components/ui/button";
import { useConfirm } from "@/components/ui/confirm-dialog";
import { SelectField, TextField } from "@/components/ui/field";
import { describedBy, Field, FormDialog } from "@/components/ui/form-dialog";
import { Card, EmptyState } from "@/components/ui/primitives";
import { ProblemNotice } from "@/components/ui/problem-notice";
import { StatusPill } from "@/components/ui/status-pill";
import {
  AREA_LABEL,
  type Equipment,
  type EquipmentArea,
  EQUIPMENT_STATE_LABEL,
  equipmentNote,
  type ExpenseMethod,
  PAID_WITH,
  wholeNumber,
} from "@/lib/inventory";
import { fieldErrorsFrom } from "@/lib/onboarding";
import type { Problem } from "@/lib/problem";
import { formatKes } from "@/lib/subscriptions";

import { runEquipmentTransition, saveEquipment } from "./actions";

type Values = {
  name: string;
  area: EquipmentArea;
  serial: string;
  notes: string;
  purchased_on: string;
  price: string;
  record: boolean;
  paid_with: ExpenseMethod;
};

type Errors = Partial<Record<keyof Values | "purchase_price_kes", string>>;

function valuesFrom(e: Equipment | null): Values {
  return {
    name: e?.name ?? "",
    area: e?.area ?? "cardio",
    serial: e?.serial ?? "",
    notes: e?.notes ?? "",
    purchased_on: e?.purchased_on ?? "",
    price: e?.purchase_price_kes ? String(e.purchase_price_kes) : "",
    record: !e,
    paid_with: "mpesa",
  };
}

/** Add equipment, or edit it. A new one's price can be recorded as an expense too. */
export function EquipmentDialog({
  slug,
  equipment,
  trigger,
}: {
  slug: string;
  equipment: Equipment | null;
  trigger: React.ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const [values, setValues] = useState<Values>(() => valuesFrom(equipment));
  const [errors, setErrors] = useState<Errors>({});
  const [problem, setProblem] = useState<Problem | null>(null);
  const [pending, startTransition] = useTransition();

  function set<K extends keyof Values>(key: K, value: Values[K]) {
    setValues((v) => ({ ...v, [key]: value }));
    setErrors((e) => ({ ...e, [key]: undefined }));
  }

  const price = wholeNumber(values.price);
  const expense = !equipment && values.record && !!price;

  function submit(e: FormEvent) {
    e.preventDefault();
    setProblem(null);
    if (!values.name.trim()) {
      setErrors({ name: "Give it a name." });
      return;
    }
    startTransition(async () => {
      const result = await saveEquipment(slug, equipment?.id ?? null, {
        name: values.name.trim(),
        area: values.area,
        serial: values.serial.trim(),
        notes: values.notes.trim(),
        purchased_on: values.purchased_on || null,
        purchase_price_kes: price || null,
        paid_with: expense ? values.paid_with : "",
      });
      if (!result.ok) {
        const fields = fieldErrorsFrom(result.problem.errors) as Errors;
        setErrors({ ...fields, price: fields.purchase_price_kes });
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
          setValues(valuesFrom(equipment));
          setErrors({});
          setProblem(null);
        }
      }}
      trigger={trigger}
      title={equipment ? `Edit ${equipment.name}` : "Add equipment"}
      submitLabel={equipment ? "Save changes" : "Add equipment"}
      pending={pending}
      onSubmit={submit}
    >
      <Field id="eq-name" error={errors.name}>
        <TextField
          id="eq-name"
          label="Name"
          placeholder="e.g. Treadmill 03"
          maxLength={80}
          value={values.name}
          onChange={(e) => set("name", e.target.value)}
          {...describedBy("eq-name", errors.name)}
        />
      </Field>
      <div className="grid grid-cols-2 gap-4 max-sm:grid-cols-1">
        <SelectField
          id="eq-area"
          label="Area"
          value={values.area}
          onChange={(e) => set("area", e.target.value as EquipmentArea)}
        >
          {Object.entries(AREA_LABEL).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </SelectField>
        <TextField
          id="eq-serial"
          label="Serial number (optional)"
          maxLength={60}
          value={values.serial}
          onChange={(e) => set("serial", e.target.value)}
        />
      </div>
      <TextField
        id="eq-notes"
        label="Notes (optional)"
        placeholder="e.g. Serviced in October"
        maxLength={200}
        value={values.notes}
        onChange={(e) => set("notes", e.target.value)}
      />
      <div className="grid grid-cols-2 gap-4 max-sm:grid-cols-1">
        <TextField
          id="eq-bought"
          label="Bought on (optional)"
          type="date"
          value={values.purchased_on}
          onChange={(e) => set("purchased_on", e.target.value)}
        />
        <Field id="eq-price" error={errors.price}>
          <TextField
            id="eq-price"
            label="Price, KES (optional)"
            inputMode="numeric"
            value={values.price}
            onChange={(e) => set("price", e.target.value.replace(/[^\d]/g, ""))}
            {...describedBy("eq-price", errors.price)}
          />
        </Field>
      </div>
      {!equipment && price ? (
        <div className="flex flex-col gap-3 rounded-[14px] border border-line bg-field p-4">
          <label className="flex items-start gap-3 text-sm">
            <input
              type="checkbox"
              checked={values.record}
              onChange={(e) => set("record", e.target.checked)}
              className="mt-0.5 size-4 accent-lime"
            />
            <span>
              <span className="font-semibold">Record KES {formatKes(price)} as an expense.</span>{" "}
              <span className="text-ink-soft">
                Leave it off for equipment bought before you used the app.
              </span>
            </span>
          </label>
          {values.record && (
            <SelectField
              id="eq-paid-with"
              label="Paid with"
              value={values.paid_with}
              onChange={(e) => set("paid_with", e.target.value as ExpenseMethod)}
            >
              {PAID_WITH.map((m) => (
                <option key={m.value} value={m.value}>
                  {m.label}
                </option>
              ))}
            </SelectField>
          )}
        </div>
      ) : null}
      {problem && <ProblemNotice problem={problem} />}
    </FormDialog>
  );
}

/** "Report a problem": takes it out of service and opens a repair. */
function FaultDialog({ slug, equipment }: { slug: string; equipment: Equipment }) {
  const [open, setOpen] = useState(false);
  const [problemText, setProblemText] = useState("");
  const [error, setError] = useState("");
  const [problem, setProblem] = useState<Problem | null>(null);
  const [pending, startTransition] = useTransition();

  function submit(e: FormEvent) {
    e.preventDefault();
    if (!problemText.trim()) {
      setError("Say what's wrong.");
      return;
    }
    startTransition(async () => {
      const result = await runEquipmentTransition(slug, equipment.id, "report_fault", {
        reason: problemText.trim(),
      });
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
          setProblemText("");
          setError("");
          setProblem(null);
        }
      }}
      trigger={<Button variant="quiet">Report a problem</Button>}
      title={`Take ${equipment.name} out of service?`}
      description="It shows as under maintenance until an admin puts it back in service."
      submitLabel="Take out of service"
      pending={pending}
      onSubmit={submit}
    >
      <Field id={`fault-${equipment.id}`} error={error}>
        <TextField
          id={`fault-${equipment.id}`}
          label="What's wrong?"
          placeholder="e.g. Belt slipping"
          maxLength={200}
          value={problemText}
          onChange={(e) => {
            setProblemText(e.target.value);
            setError("");
          }}
          {...describedBy(`fault-${equipment.id}`, error)}
        />
      </Field>
      {problem && <ProblemNotice problem={problem} />}
    </FormDialog>
  );
}

/** "Back in service": closes the repair, with what it cost if anything. */
function ReturnDialog({ slug, equipment }: { slug: string; equipment: Equipment }) {
  const [open, setOpen] = useState(false);
  const [cost, setCost] = useState("");
  const [paidWith, setPaidWith] = useState<ExpenseMethod>("mpesa");
  const [problem, setProblem] = useState<Problem | null>(null);
  const [pending, startTransition] = useTransition();
  const amount = wholeNumber(cost);

  function submit(e: FormEvent) {
    e.preventDefault();
    startTransition(async () => {
      const result = await runEquipmentTransition(slug, equipment.id, "return_to_service", {
        repair_cost_kes: amount || null,
        paid_with: amount ? paidWith : "",
      });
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
          setCost("");
          setProblem(null);
        }
      }}
      trigger={<Button variant="quiet">Back in service</Button>}
      title={`Put ${equipment.name} back in service?`}
      description="This closes its repair. If the repair cost anything, it's recorded as an expense."
      submitLabel="Back in service"
      pending={pending}
      onSubmit={submit}
    >
      <div className="grid grid-cols-2 gap-4 max-sm:grid-cols-1">
        <TextField
          id={`cost-${equipment.id}`}
          label="Repair cost, KES (optional)"
          inputMode="numeric"
          value={cost}
          onChange={(e) => setCost(e.target.value.replace(/[^\d]/g, ""))}
        />
        {amount ? (
          <SelectField
            id={`paid-${equipment.id}`}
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
      {problem && <ProblemNotice problem={problem} />}
    </FormDialog>
  );
}

function RetireButton({ slug, equipment }: { slug: string; equipment: Equipment }) {
  const confirm = useConfirm();
  const [problem, setProblem] = useState<Problem | null>(null);
  const [pending, startTransition] = useTransition();

  async function retire() {
    const ok = await confirm({
      title: `Retire ${equipment.name}?`,
      body: "Retired equipment can't be put back in service. It stays in the history.",
      confirmLabel: "Retire for good",
      danger: true,
    });
    if (!ok) return;
    startTransition(async () => {
      const result = await runEquipmentTransition(slug, equipment.id, "retire", {});
      setProblem(result.ok ? null : result.problem);
    });
  }

  return (
    <>
      <Button variant="quiet" onClick={retire} disabled={pending}>
        Retire
      </Button>
      {problem && <ProblemNotice problem={problem} />}
    </>
  );
}

/** Equipment by area, with the actions each person may take on each piece. */
export function EquipmentList({
  slug,
  items,
  isAdmin,
}: {
  slug: string;
  items: Equipment[];
  isAdmin: boolean;
}) {
  if (items.length === 0) {
    return (
      <Card className="p-8">
        <EmptyState title="No equipment yet">
          {isAdmin
            ? "Add your machines and sets, so the team can report problems with them."
            : "An admin adds the gym's equipment here."}
        </EmptyState>
      </Card>
    );
  }
  return (
    <Card className="overflow-x-auto px-6 py-2">
      <table className="w-full min-w-[760px] border-collapse text-left text-sm">
        <thead>
          <tr className="border-b border-line font-mono text-[11px] tracking-[0.14em] text-muted uppercase">
            <th className="py-3 pr-4 font-medium">Equipment</th>
            <th className="py-3 pr-4 font-medium">Area</th>
            <th className="py-3 pr-4 font-medium">Serial</th>
            <th className="py-3 pr-4 font-medium">Status</th>
            <th className="py-3 font-medium">
              <span className="sr-only">Actions</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {items.map((e) => (
            <tr key={e.id} className="border-b border-line last:border-b-0">
              <td className="py-3.5 pr-4">
                <div className="flex flex-col gap-0.5">
                  <span className="font-medium">{e.name}</span>
                  <span className="text-xs text-muted">{equipmentNote(e)}</span>
                </div>
              </td>
              <td className="py-3.5 pr-4 text-ink-soft">{AREA_LABEL[e.area ?? "other"]}</td>
              <td className="py-3.5 pr-4 font-mono text-xs text-muted">{e.serial}</td>
              <td className="py-3.5 pr-4">
                <StatusPill state={e.state} label={EQUIPMENT_STATE_LABEL[e.state]} />
              </td>
              <td className="py-3.5">
                <div className="flex flex-wrap justify-end gap-1.5">
                  {e.available_transitions.includes("report_fault") && (
                    <FaultDialog slug={slug} equipment={e} />
                  )}
                  {e.available_transitions.includes("return_to_service") && (
                    <ReturnDialog slug={slug} equipment={e} />
                  )}
                  {e.available_transitions.includes("retire") && (
                    <RetireButton slug={slug} equipment={e} />
                  )}
                  {isAdmin && e.state !== "retired" && (
                    <EquipmentDialog
                      slug={slug}
                      equipment={e}
                      trigger={<Button variant="quiet">Edit</Button>}
                    />
                  )}
                </div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </Card>
  );
}
