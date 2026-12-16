import { useState } from "react";
import type { SubmitEvent } from "react";
import { postJson } from "./api";
import type { ModelAllowed, SettingChange, SettingsInForce } from "./api";
import { Button } from "./Button";
import { ConfirmDialog } from "./ConfirmDialog";
import { DataTable } from "./DataTable";
import { dateTime, money, words } from "./format";
import { useHandler } from "./handler";
import { usePolling } from "./hooks";
import { Empty, Loading, NotResponding } from "./Notice";
import { PageHeader } from "./PageHeader";
import {
  APPROVAL_LIMIT,
  FIELDS,
  NOISE,
  OBJECTIVES,
  ROUNDS,
  settingsFrom,
  shown,
  TOLERANCE,
  typed,
  UNIT_LABELS,
  untyped,
  valuesOf,
} from "./settingFields";
import type { Field, Values } from "./settingFields";
import { savedTheme, saveTheme, THEME_LABELS } from "./theme";
import type { Theme } from "./theme";

type Drafts = Partial<Record<string, string>>;

interface Form {
  values: Values;
  changes: SettingChange[];
  drafts: Drafts;
  editable: boolean;
  edit: (name: string, text: string) => void;
}

function lastChange(form: Form, field: Field): string {
  const change = form.changes.find((c) => c.setting === field.name);
  return change
    ? `${change.changed_by}, ${dateTime(change.changed_at)}`
    : "Starting value";
}

function Setting({ field, form }: Readonly<{ field: Field; form: Form }>) {
  const value = form.values[field.name];
  return (
    <div className="setting">
      <label>
        <span>{field.label}</span>
        <span className="setting-value">
          <input
            type="number"
            min={field.min}
            max={field.max}
            step={field.step}
            required
            disabled={!form.editable}
            value={form.drafts[field.name] ?? typed(field, value)}
            onChange={(e) => {
              form.edit(field.name, e.target.value);
            }}
          />
          <span className="unit">{UNIT_LABELS[field.unit]}</span>
        </span>
      </label>
      <span className="muted">{lastChange(form, field)}</span>
    </div>
  );
}

function Group({
  title,
  about,
  fields,
  form,
}: Readonly<{ title: string; about: string; fields: Field[]; form: Form }>) {
  return (
    <section className="panel">
      <h3>{title}</h3>
      <p className="muted">{about}</p>
      <div className="settings">
        {fields.map((field) => (
          <Setting key={field.name} field={field} form={form} />
        ))}
      </div>
    </section>
  );
}

interface Edited {
  field: Field;
  old: number;
  new: number;
}

function editsIn(drafts: Drafts, values: Values): Edited[] {
  return FIELDS.flatMap((field) => {
    const draft = drafts[field.name];
    const old = values[field.name];
    if (draft === undefined || Number(draft) === typed(field, old)) return [];
    return [{ field, old, new: untyped(field, Number(draft)) }];
  });
}

function BusinessSettings({
  data,
  refresh,
}: Readonly<{ data: SettingsInForce; refresh: () => Promise<void> }>) {
  const handler = useHandler();
  const [drafts, setDrafts] = useState<Drafts>({});
  const [confirming, setConfirming] = useState(false);
  const values = valuesOf(data.settings);
  const edits = editsIn(drafts, values);
  const form: Form = {
    values,
    changes: data.changes,
    drafts,
    editable: handler.can_approve_over_limit,
    edit: (name, text) => {
      setDrafts((d) => ({ ...d, [name]: text }));
    },
  };

  const submit = (event: SubmitEvent<HTMLFormElement>) => {
    event.preventDefault();
    setConfirming(true);
  };

  const save = async () => {
    const changed = Object.fromEntries(
      edits.map((edit) => [edit.field.name, edit.new]),
    );
    await postJson("/api/settings", settingsFrom({ ...values, ...changed }));
    await refresh();
    setDrafts({});
  };

  return (
    <form className="stack" onSubmit={submit}>
      {!form.editable && (
        <p className="panel notice">
          You can see the settings but not change them. Only a handler who can
          sign off payouts over the limit can.
        </p>
      )}
      <Group
        title="Approval limit"
        about="A payout over this waits for a handler's sign-off. A new limit applies to the decisions recorded after it."
        fields={[APPROVAL_LIMIT]}
        form={form}
      />
      <Group
        title="Business objectives"
        about="The least a new version of the claim agent must reach on the held-out claims to be kept."
        fields={OBJECTIVES}
        form={form}
      />
      <div className="halves">
        <Group
          title="Noise"
          about="How far a measure must improve before it counts. Accuracy and the grade are differences; cost and time are shares of the old value."
          fields={NOISE}
          form={form}
        />
        <Group
          title="Tolerance"
          about="How far a measure may get worse in a version that improves another, measured in the same way."
          fields={TOLERANCE}
          form={form}
        />
      </div>
      <Group
        title="The improver's rounds"
        about="What one round may spend on its model calls, evaluations and judge, and how many claim agents work at once in its evaluations. A round keeps the settings it started with."
        fields={ROUNDS}
        form={form}
      />
      {form.editable && (
        <div className="form-actions">
          <Button type="submit" disabled={edits.length === 0}>
            Save changes
          </Button>
          <Button
            kind="quiet"
            disabled={edits.length === 0}
            onClick={() => {
              setDrafts({});
            }}
          >
            Undo
          </Button>
        </div>
      )}
      {confirming && (
        <ConfirmDialog
          title="Change the settings?"
          confirm="Change settings"
          onConfirm={save}
          onClose={() => {
            setConfirming(false);
          }}
        >
          <ul>
            {edits.map((edit) => (
              <li key={edit.field.name}>
                {edit.field.label}: {shown(edit.field, edit.old)} to{" "}
                {shown(edit.field, edit.new)}
              </li>
            ))}
          </ul>
        </ConfirmDialog>
      )}
    </form>
  );
}

function Models({ models }: Readonly<{ models: ModelAllowed[] }>) {
  return (
    <section className="panel">
      <h3>Models allowed</h3>
      <p className="muted">
        The models the claim agent may use. IT sets these, so they can&apos;t be
        changed here.
      </p>
      <DataTable
        label="Models allowed"
        rows={models}
        rowKey={(m) => m.model}
        columns={[
          {
            head: "Model",
            cell: (m) => <span className="mono">{m.model}</span>,
          },
          {
            head: "Reasoning efforts",
            cell: (m) => m.reasoning_efforts.map(words).join(", "),
          },
          {
            head: "Input, per million tokens",
            number: true,
            cell: (m) => money(m.input_price),
          },
          {
            head: "Output, per million tokens",
            number: true,
            cell: (m) => money(m.output_price),
          },
        ]}
      />
    </section>
  );
}

function fieldNamed(name: string): Field {
  const field = FIELDS.find((f) => f.name === name);
  if (!field) throw new Error(`No setting ${name}`);
  return field;
}

function Changes({ changes }: Readonly<{ changes: SettingChange[] }>) {
  return (
    <section className="panel">
      <h3>Changes so far</h3>
      {changes.length === 0 ? (
        <Empty>
          Nobody has changed a setting yet. Each change shows here with who made
          it and when.
        </Empty>
      ) : (
        <DataTable
          label="Changes to the settings"
          rows={changes}
          rowKey={(c) => `${c.changed_at} ${c.setting} ${String(c.new)}`}
          columns={[
            { head: "Setting", cell: (c) => fieldNamed(c.setting).label },
            {
              head: "From",
              number: true,
              cell: (c) => shown(fieldNamed(c.setting), c.old),
            },
            {
              head: "To",
              number: true,
              cell: (c) => shown(fieldNamed(c.setting), c.new),
            },
            { head: "Changed by", cell: (c) => c.changed_by },
            { head: "When", cell: (c) => dateTime(c.changed_at) },
          ]}
        />
      )}
    </section>
  );
}

function Appearance() {
  const [theme, setTheme] = useState(savedTheme);
  return (
    <section className="panel">
      <h3>Appearance</h3>
      <p className="muted">Only this browser remembers it.</p>
      <div className="choices" role="radiogroup" aria-label="Appearance">
        {(Object.keys(THEME_LABELS) as Theme[]).map((choice) => (
          <label key={choice}>
            <input
              type="radio"
              name="theme"
              checked={theme === choice}
              onChange={() => {
                saveTheme(choice);
                setTheme(choice);
              }}
            />
            {THEME_LABELS[choice]}
          </label>
        ))}
      </div>
    </section>
  );
}

export function SettingsPage() {
  const { data, failed, refresh } = usePolling<SettingsInForce>(
    "/api/settings",
    5000,
  );
  return (
    <>
      <PageHeader title="Settings">
        The numbers the claims desk and the improver work to, who changed them
        and when.
      </PageHeader>
      <Appearance />
      {failed && <NotResponding />}
      {data === undefined ? (
        !failed && <Loading what="the settings" />
      ) : (
        <>
          <BusinessSettings data={data} refresh={refresh} />
          <Models models={data.models_allowed} />
          <Changes changes={data.changes} />
        </>
      )}
    </>
  );
}
