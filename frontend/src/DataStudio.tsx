import { useState } from "react";
import type { FormEvent } from "react";
import { Icon } from "./Icons";
import { api, faDate, format, json, metricLabels, useQuery } from "./api";
import type { Dataset, Schema, Scope } from "./api";
import { Card, Empty, Heading, Notice } from "./ui";

const fieldName: Record<string, string> = {
  ...metricLabels,
  date: "تاریخ",
  snapshot_date: "تاریخ ثبت",
  invoice_id: "شناسه فاکتور",
  due_date: "سررسید",
  amount: "مبلغ",
  kind: "نوع",
  currency: "ارز",
  basis: "مبنای ثبت",
  department: "واحد",
};
const categories: Record<string, string> = {
  revenue: "درآمد",
  cost_of_sales: "بهای تمام‌شده",
  fixed_expense: "هزینه ثابت",
  variable_expense: "هزینه متغیر",
  cash_in: "وجه ورودی",
  cash_out: "وجه خروجی",
  actual: "واقعی",
  budget: "بودجه",
  forecast: "پیش‌بینی",
  opening_balance: "مانده آغازین",
};
function display(value: unknown, type: string) {
  if (value == null) return "—";
  if (type === "date") return faDate(String(value));
  if (type === "currency" || type === "numeric") return format(String(value));
  return typeof value === "boolean"
    ? value
      ? "بله"
      : "خیر"
    : (categories[String(value)] ?? String(value));
}

export function DataStudio({ scope, refresh }: { scope: Scope; refresh: () => void }) {
  const [picked, setPicked] = useState("");
  const ds = scope.datasets.find((item) => item.id === picked) ?? scope.datasets[0];
  const [mode, setMode] = useState<"new" | "import" | "create" | null>(null);
  const canWrite = scope.workspace.role !== "viewer";
  return (
    <div className="page-content data-page">
      <div className="toolbar">
        <div className="dataset-title">
          <span className="dataset-icon">
            <Icon name="table" />
          </span>
          <label>
            مجموعه‌داده
            <select
              aria-label="مجموعه‌داده"
              value={ds?.id ?? ""}
              onChange={(e) => {
                setPicked(e.target.value);
                setMode(null);
              }}
            >
              <option value="" disabled>
                انتخاب کنید
              </option>
              {scope.datasets.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name}
                </option>
              ))}
            </select>
          </label>
        </div>
        {canWrite && (
          <div className="toolbar-actions">
            <button
              className="secondary-btn"
              onClick={() => setMode(mode === "create" ? null : "create")}
            >
              مجموعه‌داده جدید
            </button>
            {ds && (
              <>
                <button
                  className="secondary-btn"
                  onClick={() => setMode(mode === "import" ? null : "import")}
                >
                  ورود CSV / Excel
                </button>
                <button
                  className="primary-btn"
                  onClick={() => setMode(mode === "new" ? null : "new")}
                >
                  <Icon name="plus" /> رکورد جدید
                </button>
              </>
            )}
          </div>
        )}
      </div>
      {mode === "create" && (
        <DatasetForm
          scope={scope}
          done={(id) => {
            setPicked(id);
            setMode(null);
            refresh();
          }}
        />
      )}
      {ds ? (
        <Records
          key={ds.id}
          scope={scope}
          dataset={ds}
          mode={mode}
          close={() => setMode(null)}
          canWrite={canWrite}
        />
      ) : (
        <Card>
          <Empty>هنوز مجموعه‌داده‌ای ایجاد نشده است.</Empty>
        </Card>
      )}
    </div>
  );
}

function DatasetForm({ scope, done }: { scope: Scope; done: (id: string) => void }) {
  const templates = useQuery(
    () => api<Schema["DatasetInput"][]>(scope.root + "/dataset-templates", scope.token),
    [scope.root, scope.token],
  );
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const template = templates.data?.find((t) => t.name === data.get("template"));
    if (!template) return;
    setBusy(true);
    setError("");
    try {
      const ds = await api<Dataset>(
        scope.root + "/datasets",
        scope.token,
        json({ ...template, name: data.get("name") }),
      );
      done(ds.id);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Card className="form-card">
      <Heading title="ساخت مجموعه‌داده از قالب" />
      <Notice error={error || templates.error} waiting={templates.loading} />
      <form className="controls" onSubmit={submit}>
        <label>
          قالب
          <select name="template" required>
            {templates.data?.map((t) => (
              <option key={t.name}>{t.name}</option>
            ))}
          </select>
        </label>
        <label>
          نام مجموعه‌داده
          <input name="name" required maxLength={120} />
        </label>
        <button className="primary-btn" disabled={busy || !templates.data}>
          ایجاد مجموعه‌داده
        </button>
      </form>
    </Card>
  );
}

function Records({
  scope,
  dataset,
  mode,
  close,
  canWrite,
}: {
  scope: Scope;
  dataset: Dataset;
  mode: "new" | "import" | "create" | null;
  close: () => void;
  canWrite: boolean;
}) {
  const base = `${scope.root}/datasets/${dataset.id}`;
  const [offset, setOffset] = useState(0);
  const [search, setSearch] = useState("");
  const [input, setInput] = useState("");
  const [reload, setReload] = useState(0);
  const [selected, setSelected] = useState<Schema["RecordView"] | null>(null);
  const [editing, setEditing] = useState(false);
  const query = useQuery(
    () =>
      api<Schema["RecordPage"]>(
        `${base}/records?${new URLSearchParams({ offset: String(offset), limit: "25", search })}`,
        scope.token,
      ),
    [base, offset, search, reload, scope.token],
  );
  const revisions = useQuery(
    () =>
      selected
        ? api<Schema["Revision"][]>(`${base}/records/${selected.id}/revisions`, scope.token)
        : Promise.resolve([]),
    [base, selected?.id, reload, scope.token],
  );
  const after = () => {
    setReload((n) => n + 1);
    setSelected(null);
    close();
  };
  return (
    <>
      {mode === "new" && <RecordForm key="new" scope={scope} dataset={dataset} done={after} />}
      {mode === "import" && (
        <Importer scope={scope} dataset={dataset} refreshed={() => setReload((n) => n + 1)} />
      )}
      <Card className="table-card">
        <div className="table-toolbar">
          <Heading title="رکوردها" />
          <form
            className="inline-form"
            onSubmit={(e) => {
              e.preventDefault();
              setSearch(input);
              setOffset(0);
            }}
          >
            <input
              aria-label="جست‌وجوی رکورد"
              placeholder="جست‌وجوی رکورد"
              value={input}
              maxLength={100}
              onChange={(e) => setInput(e.target.value)}
            />
            <button className="secondary-btn">
              <Icon name="search" /> جست‌وجو
            </button>
          </form>
        </div>
        <Notice waiting={query.loading} error={query.error} />
        {query.data?.items.length ? (
          <div className="data-table-wrap">
            <table>
              <thead>
                <tr>
                  {dataset.fields.map((f) => (
                    <th key={f.key}>{fieldName[f.key] ?? f.key}</th>
                  ))}
                  <th>جزئیات</th>
                </tr>
              </thead>
              <tbody>
                {query.data.items.map((row) => (
                  <tr key={row.id}>
                    {dataset.fields.map((f) => (
                      <td key={f.key}>{display(row.data[f.key], f.type)}</td>
                    ))}
                    <td>
                      <button
                        className="text-btn"
                        onClick={() => {
                          setSelected(row);
                          setEditing(false);
                        }}
                      >
                        نمایش
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          !query.loading && !query.error && <Empty>رکوردی پیدا نشد.</Empty>
        )}
        <div className="table-footer">
          <span>{query.data ? `${format(query.data.items.length)} رکورد در این صفحه` : ""}</span>
          <div>
            <button
              disabled={offset === 0 || query.loading}
              onClick={() => setOffset((n) => n - 25)}
            >
              قبلی
            </button>
            <button
              disabled={!query.data?.has_more || query.loading}
              onClick={() => setOffset((n) => n + 25)}
            >
              بعدی
            </button>
          </div>
        </div>
      </Card>
      {selected && (
        <>
          <button
            className="detail-scrim"
            aria-label="بستن رکورد"
            onClick={() => setSelected(null)}
          />
          <aside className="detail-panel" aria-label="جزئیات رکورد">
            <div className="panel-head">
              <h2>جزئیات رکورد</h2>
              <button
                className="icon-btn"
                aria-label="بستن رکورد"
                onClick={() => setSelected(null)}
              >
                <Icon name="close" />
              </button>
            </div>
            {canWrite && (
              <button className="secondary-btn" onClick={() => setEditing(!editing)}>
                {editing ? "انصراف" : "ویرایش رکورد"}
              </button>
            )}
            {editing ? (
              <RecordForm scope={scope} dataset={dataset} record={selected} done={after} />
            ) : (
              <dl className="details">
                {dataset.fields.map((f) => (
                  <div key={f.key}>
                    <dt>{fieldName[f.key] ?? f.key}</dt>
                    <dd>{display(selected.data[f.key], f.type)}</dd>
                  </div>
                ))}
              </dl>
            )}
            <section className="history">
              <h3>تاریخچه رکورد</h3>
              <Notice error={revisions.error} waiting={revisions.loading} />
              {revisions.data?.map((r) => (
                <p key={r.version}>
                  <i /> نسخه {format(r.version)} • <bdi>{r.operation}</bdi> •{" "}
                  {faDate(r.occurred_at)}
                </p>
              ))}
            </section>
          </aside>
        </>
      )}
    </>
  );
}

function RecordForm({
  scope,
  dataset,
  record,
  done,
}: {
  scope: Scope;
  dataset: Dataset;
  record?: Schema["RecordView"];
  done: () => void;
}) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    const data = Object.fromEntries(
      dataset.fields.map((f) => {
        const value = values.get(f.key);
        return [f.key, value === "" ? null : f.type === "boolean" ? value === "true" : value];
      }),
    );
    setBusy(true);
    setError("");
    try {
      await api(
        `${scope.root}/datasets/${dataset.id}/records${record ? "/" + record.id : ""}`,
        scope.token,
        json(record ? { data, version: record.version } : { data }, record ? "PATCH" : "POST"),
      );
      done();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Card className="form-card">
      <Heading title={record ? "ویرایش رکورد" : "افزودن رکورد"} />
      <Notice error={error} />
      <form className="controls" onSubmit={submit}>
        {dataset.fields.map((f) => {
          const value = record?.data[f.key];
          const defaultValue = value == null ? "" : String(value);
          return (
            <label key={f.key}>
              {fieldName[f.key] ?? f.key}
              {f.type === "category" || f.type === "boolean" ? (
                <select name={f.key} defaultValue={defaultValue} required={f.required}>
                  <option value="">انتخاب کنید</option>
                  {(f.type === "boolean" ? ["true", "false"] : (f.categories ?? [])).map((v) => (
                    <option value={v} key={v}>
                      {v === "true" ? "بله" : v === "false" ? "خیر" : (categories[v] ?? v)}
                    </option>
                  ))}
                </select>
              ) : (
                <input
                  name={f.key}
                  type={f.type === "date" ? "date" : "text"}
                  inputMode={["numeric", "currency"].includes(f.type) ? "decimal" : undefined}
                  required={f.required}
                  defaultValue={defaultValue}
                />
              )}
            </label>
          );
        })}
        <button className="primary-btn" disabled={busy}>
          ذخیره
        </button>
      </form>
    </Card>
  );
}

export function Importer({
  scope,
  dataset,
  refreshed,
}: {
  scope: Scope;
  dataset: Dataset;
  refreshed: () => void;
}) {
  const [status, setStatus] = useState<Schema["ImportResult"]>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [suggestions, setSuggestions] = useState<Record<string, string[]>>();
  async function inspect(file?: File) {
    setStatus(undefined);
    setSuggestions(undefined);
    setError("");
    if (!file) return;
    setBusy(true);
    const payload = new FormData();
    payload.set("file", file);
    try {
      setSuggestions(await api<Record<string, string[]>>(
        scope.root + "/datasets/" + dataset.id + "/suggest-columns",
        scope.token, {method: "POST", body: payload},
      ));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setStatus(undefined);
    const fields = new FormData(event.currentTarget);
    const payload = new FormData();
    const file = fields.get("file");
    if (file instanceof File) payload.set("file", file);
    payload.set(
      "mapping",
      JSON.stringify(
        Object.fromEntries(
          dataset.fields.flatMap((f) => {
            const column = String(fields.get("column-"+f.key) ?? "");
            return column ? [[f.key, column]] : [];
          }),
        ),
      ),
    );
    try {
      setStatus(
        await api<Schema["ImportResult"]>(
          `${scope.root}/datasets/${dataset.id}/imports`,
          scope.token,
          { method: "POST", body: payload },
        ),
      );
      refreshed();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Card className="form-card">
      <Heading title="ورود فایل و نگاشت ستون‌ها" />
      <p className="muted">ستون‌های پیشنهادی را پیش از ورود فایل بررسی کنید. ستون‌های مبهم را خودتان انتخاب کنید.</p>
      <form className="controls" onSubmit={submit}>
        <label>
          فایل
          <input name="file" type="file" accept=".csv,.xlsx" required disabled={busy} onChange={(e)=>void inspect(e.target.files?.[0])} />
        </label>
        {dataset.fields.map((f) => (
          <label key={f.key}>
            {fieldName[f.key] ?? f.key}
            <input key={JSON.stringify(suggestions?.[f.key])} name={"column-"+f.key}
              list={"headers-"+f.key} defaultValue={suggestions?.[f.key]?.length===1 ? suggestions[f.key][0] : ""}
              required={f.required} />
            <datalist id={"headers-"+f.key}>{suggestions?.[f.key]?.map(v=><option key={v} value={v}/>)}</datalist>
            {(suggestions?.[f.key]?.length??0)>1 && <small>چند گزینه پیدا شد. ستون درست را انتخاب کنید.</small>}
          </label>
        ))}
        <button className="primary-btn" disabled={busy}>
          ورود فایل
        </button>
      </form>
      <Notice error={error} waiting={busy} />
      {status && (
        <div className="notice" role="status">
          {format(status.imported)} رکورد وارد شد. {format(status.errors.length)} خطا.
          <ul>
            {status.errors.map((e) => (
              <li key={e.row}>
                ردیف {format(e.row)}: {e.detail}
              </li>
            ))}
          </ul>
        </div>
      )}
    </Card>
  );
}
