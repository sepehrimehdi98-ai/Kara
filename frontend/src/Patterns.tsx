import { useState } from "react";
import { api, format, json, monthRange, useQuery } from "./api";
import type { Scope, Schema, Dataset } from "./api";
import { Card, Heading, Notice } from "./ui";

const names: Record<string, string> = {
  last_change: "تغییر نسبت به ماه قبل",
  rolling_mean: "میانگین سه ماه آخر",
  outlier: "مقدار غیرعادی در ماه آخر",
  recent_shift: "تفاوت میانگین دو فصل سه‌ماهه اخیر",
  robust_z: "امتیاز انحراف مقاوم",
  constant_history_departure: "تغییر پس از دوره ثابت",
  pearson: "همبستگی پیرسون",
  retention: "نسبت حفظ اعضای ماه قبل",
  hhi: "شاخص تمرکز",
  largest_share: "سهم بزرگ‌ترین گروه",
  annual_lag_correlation: "همبستگی با ۱۲ ماه قبل",
  mae: "میانگین خطای برآورد",
  baseline_mae: "میانگین خطای روش مبنا",
  next_month_estimate: "برآورد مشروط ماه بعد",
  insufficient: "تحلیل با داده ناکافی",
  supported: "تحلیل دارای داده کافی",
  external_requests: "درخواست‌های تحلیل بیرونی",
  clarifications: "درخواست‌های رفع ابهام",
  provider_enabled: "مجوز پردازش بیرونی در سرور",
};
function values(items: Record<string, unknown>) {
  return (
    <dl className="details">
      {Object.entries(items).map(([k, v]) => (
        <div key={k}>
          <dt>{names[k] ?? k}</dt>
          <dd dir="auto">
            {typeof v === "boolean"
              ? v
                ? "بله"
                : "خیر"
              : v == null
                ? "نامشخص"
                : format(String(v))}
          </dd>
        </div>
      ))}
    </dl>
  );
}
export function Patterns({ scope }: { scope: Scope }) {
  const [id, pick] = useState("");
  const ds = scope.datasets.find((d) => d.id === id) ?? scope.datasets[0];
  const admin = ["owner", "administrator"].includes(scope.workspace.role);
  const [epoch, update] = useState(0);
  const ops = useQuery(
    () =>
      admin
        ? api<Record<string, number | boolean>>(scope.root + "/operations", scope.token)
        : Promise.resolve({}),
    [scope.root, epoch, admin],
  );
  return (
    <div className="page-content">
      <Card className="form-card">
        <Heading title="تحلیل الگوهای ماهانه" caption="فقط مقادیر قابل جمع را انتخاب کنید" />
        <div className="controls">
          <label>
            مجموعه داده
            <select value={ds?.id ?? ""} onChange={(e) => pick(e.target.value)}>
              {scope.datasets.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.name}
                </option>
              ))}
            </select>
          </label>
        </div>
        {ds ? (
          <Profile
            key={ds.id + scope.period.end}
            ds={ds}
            scope={scope}
            admin={admin}
            refresh={() => update((v) => v + 1)}
          />
        ) : (
          <p className="muted">ابتدا یک مجموعه داده بسازید.</p>
        )}
      </Card>
      {admin && (
        <Card className="form-card">
          <Heading title="پایش فضای کاری" caption="مجموع فعالیت‌های ثبت‌شده" />
          <Notice error={ops.error} waiting={ops.loading} />
          {ops.data && values(ops.data)}
        </Card>
      )}
    </div>
  );
}
function Profile({
  ds,
  scope,
  admin,
  refresh,
}: {
  ds: Dataset;
  scope: Scope;
  admin: boolean;
  refresh: () => void;
}) {
  const root = scope.root + "/datasets/" + ds.id;
  const [epoch, reload] = useState(0);
  const state = useQuery(
    () => api<Schema["Profile"]>(root + "/profile", scope.token),
    [root, epoch],
  );
  const [result, show] = useState<Schema["Result"]>();
  const [busy, wait] = useState(false);
  const [error, warn] = useState("");
  const [span, setSpan] = useState(6);
  const p = state.data;
  if (!p) return <Notice waiting={state.loading} error={state.error} />;
  const { mapping: m, suggestions: s, version } = p;
  const series = ds.fields.find((f) => ["metric", "kind"].includes(f.key));
  const end = new Date(scope.period.end);
  const y = end.getUTCFullYear(),
    month = end.getUTCMonth();
  const period = { start: monthRange(y, month - span + 1).start, end: monthRange(y, month).end };
  async function execute(mapping?: Schema["Mapping"] | null) {
    wait(true);
    warn("");
    show(undefined);
    try {
      if (mapping === undefined)
        show(
          await api<Schema["Result"]>(
            root + "/patterns",
            scope.token,
            json({ ...period, version }),
          ),
        );
      else {
        await api(root + "/profile", scope.token, json({ mapping, version }, "PUT"));
        reload((n) => n + 1);
      }
      refresh();
    } catch (e) {
      warn((e as Error).message);
    } finally {
      wait(false);
    }
  }
  function select(label: string, key: "day" | "measure" | "entity" | "related", optional = false) {
    return (
      <label>
        {label}
        <select name={key} defaultValue={m?.[key] ?? ""} required={!optional}>
          <option value="">{optional ? "بدون انتخاب" : "انتخاب ستون"}</option>
          {s[key === "related" ? "measure" : key].map((f) => (
            <option key={f}>{f}</option>
          ))}
        </select>
      </label>
    );
  }
  return (
    <>
      <p className="muted">
        {m
          ? "تعریف تأییدشده · نسخه " + format(version) + " · " + m.measure + " / " + m.unit
          : "برای شروع، مدیر باید تعریف شاخص را تأیید کند."}
      </p>
      {admin && (
        <details open={!m}>
          <summary>تعریف و تأیید شاخص</summary>
          <p className="muted">
            مانده حساب یا موجودی را جمع نزنید. برای دفتر مالی فقط رکوردهای واقعی از یک نوع مانند
            revenue بررسی می‌شوند.
          </p>
          <form
            key={version}
            className="controls"
            onSubmit={(e) => {
              e.preventDefault();
              const f = new FormData(e.currentTarget);
              const read = (k: string) => String(f.get(k) ?? "").trim();
              void execute({
                day: read("day"),
                measure: read("measure"),
                unit: read("unit"),
                related: read("related") || null,
                entity: read("entity") || null,
                series: read("series") || null,
              });
            }}
          >
            {select("تاریخ", "day")}
            {select("مقدار", "measure")}
            {select("مقدار دوم برای همبستگی", "related", true)}
            {select("گروه یا مشتری", "entity", true)}
            {series && (
              <label>
                مقدار دقیق {series.key}
                <input
                  name="series"
                  required
                  defaultValue={m?.series ?? ""}
                  list="series-options"
                />
                <datalist id="series-options">
                  {series.categories?.map((v) => (
                    <option value={v} key={v} />
                  ))}
                </datalist>
              </label>
            )}
            <label>
              واحد
              <select name="unit" defaultValue={m?.unit ?? scope.workspace.currency}>
                {Array.from(new Set([scope.workspace.currency, "IRR", "USD", "EUR", "count"])).map(
                  (u) => (
                    <option value={u} key={u}>
                      {u === "count" ? "تعداد" : u}
                    </option>
                  ),
                )}
              </select>
            </label>
            <button className="primary-btn" disabled={busy}>
              تأیید و ذخیره
            </button>
            {m && (
              <button
                type="button"
                className="secondary-btn"
                disabled={busy}
                onClick={() => void execute(null)}
              >
                لغو تأیید
              </button>
            )}
          </form>
        </details>
      )}
      {m && (
        <div className="controls">
          <label>
            ماه‌های تقویمی تا پایان ماه انتخابی
            <select
              disabled={busy}
              value={span}
              onChange={(e) => {
                setSpan(Number(e.target.value));
                show(undefined);
              }}
            >
              {[3, 6, 12, 24, 36].map((n) => (
                <option value={n} key={n}>
                  {format(n)} ماه
                </option>
              ))}
            </select>
          </label>
          <button className="primary-btn" disabled={busy} onClick={() => void execute()}>
            تحلیل داده‌ها
          </button>
          <small dir="ltr">
            {period.start} — {period.end}
          </small>
        </div>
      )}
      <Notice waiting={busy} error={error} />
      {result && <Readout result={result} />}
    </>
  );
}
function Readout({ result }: { result: Schema["Result"] }) {
  const { status, missing_months, observed, ...stats } = result.statistics;
  return (
    <section aria-live="polite">
      <p className="muted">
        {status === "insufficient"
          ? "تاریخچه کافی نیست. ماه‌های بدون داده به‌عنوان صفر محاسبه نمی‌شوند."
          : "این الگوها رابطه علّی را اثبات نمی‌کنند. برآورد فقط در صورت کاهش خطا نسبت به روش مبنا نمایش داده می‌شود."}
      </p>
      {Array.isArray(missing_months) && missing_months.length > 0 && (
        <p dir="ltr">{missing_months.join(", ")}</p>
      )}
      {values(stats)}
      <Heading title={"جمع ماهانه · " + result.unit} />
      {values(observed as Record<string, string>)}
      <details className="chat-evidence">
        <summary>{format(result.records.length)} رکورد پشتیبان</summary>
        {result.records.map((r) => (
          <p key={r.record_id} dir="ltr">
            {r.record_id} · v{r.version}
          </p>
        ))}
      </details>
    </section>
  );
}
