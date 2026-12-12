import { useState } from "react";
import type { FormEvent } from "react";
import { Icon } from "./Icons";
import { api, faDate, financialInput, format, json, ledgers, metricLabels, useQuery } from "./api";
import type { Schema, Scope } from "./api";
import { Card, Empty, Heading, Notice, Trend } from "./ui";
import { statuses, titleOf } from "./Dashboard";
import { Importer } from "./DataStudio";

export function Analytics({ scope }: { scope: Scope }) {
  const [picked, setPicked] = useState("");
  const [output, setOutput] = useState<Schema["app__analytics__AnalysisResult"]>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const compatible = scope.datasets.filter((d) => d.fields.some((f) => f.type === "date"));
  const ds = compatible.find((d) => d.id === picked) ?? compatible[0];
  const [op, setOp] = useState("count");
  async function run(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!ds) return;
    const fields = new FormData(event.currentTarget);
    setBusy(true);
    setError("");
    setOutput(undefined);
    try {
      setOutput(
        await api<Schema["app__analytics__AnalysisResult"]>(
          scope.root + "/analytics/query",
          scope.token,
          json({
            ...scope.period,
            dataset_id: ds.id,
            date_field: fields.get("date"),
            dimension: fields.get("dimension"),
            aggregate: op,
            measure: fields.get("measure"),
            chart: fields.get("chart"),
          }),
        ),
      );
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="page-content">
      <Card className="form-card">
        <Heading title="تحلیل مجموعه‌داده" />
        {!ds ? (
          <Empty>ابتدا مجموعه داده‌ای با ستون تاریخ ایجاد کنید.</Empty>
        ) : (
          <form className="controls" key={ds.id} onSubmit={run}>
            <label>
              مجموعه‌داده
              <select
                value={ds.id}
                onChange={(e) => {
                  setPicked(e.target.value);
                  setOutput(undefined);
                  setOp("count");
                }}
              >
                {compatible.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              ستون تاریخ
              <select name="date">
                {ds.fields
                  .filter((f) => f.type === "date")
                  .map((f) => (
                    <option key={f.key}>{f.key}</option>
                  ))}
              </select>
            </label>
            <label>
              گروه‌بندی
              <select name="dimension">
                {ds.fields
                  .filter((f) => f.type !== "currency")
                  .map((f) => (
                    <option key={f.key}>{f.key}</option>
                  ))}
              </select>
            </label>
            <label>
              محاسبه
              <select value={op} onChange={(e) => setOp(e.target.value)}>
                <option value="count">تعداد</option>
                {ds.fields.some((f) => f.type === "numeric") && (
                  <>
                    <option value="sum">جمع</option>
                    <option value="mean">میانگین</option>
                  </>
                )}
              </select>
            </label>
            {op !== "count" && (
              <label>
                مقدار
                <select name="measure">
                  {ds.fields
                    .filter((f) => f.type === "numeric")
                    .map((f) => (
                      <option key={f.key}>{f.key}</option>
                    ))}
                </select>
              </label>
            )}
            <label>
              نمودار
              <select name="chart">
                <option value="bar">میله‌ای</option>
                <option value="line">خطی</option>
              </select>
            </label>
            <button className="primary-btn" disabled={busy}>
              اجرای تحلیل
            </button>
          </form>
        )}
        <Notice error={error} waiting={busy} />
      </Card>
      {output && (
        <Card className="performance-card">
          <Heading title="نتیجه تحلیل" />
          <Trend
            kind={output.chart === "line" ? "line" : "bar"}
            points={output.points.map((p) => ({
              label: String(p.dimension ?? "بدون مقدار"),
              values: [Number(p.value)],
            }))}
            series={["مقدار"]}
          />
        </Card>
      )}
    </div>
  );
}

export function Intelligence({
  scope,
  open,
  reload,
}: {
  scope: Scope;
  open: (issue: Schema["Issue"]) => void;
  reload: number;
}) {
  const [state, setState] = useState("all");
  const [error, setError] = useState("");
  const [generation, setGeneration] = useState(0);
  const [busy, setBusy] = useState(false);
  const results = useQuery(
    () => api<Schema["Issue"][]>(scope.root + "/issues", scope.token),
    [scope.root, scope.token, generation, reload],
  );
  const items = results.data ?? [];
  const visible = items.filter((i) => state === "all" || i.status === state);
  const dataset = ledgers(scope.datasets)[0];
  async function detect() {
    if (!dataset) return;
    setBusy(true);
    setError("");
    try {
      await api(scope.root + "/issues/detect", scope.token, json(financialInput(scope, dataset)));
      setGeneration((n) => n + 1);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="page-content">
      <div className="intel-stats">
        {Object.entries(statuses).map(([key, label]) => (
          <div key={key}>
            <b>{format(items.filter((i) => i.status === key).length)}</b>
            <span>{label}</span>
          </div>
        ))}
      </div>
      <div className="filter-row">
        {Object.entries({ all: "همه یافته‌ها", ...statuses }).map(([key, label]) => (
          <button key={key} className={state === key ? "active" : ""} onClick={() => setState(key)}>
            {label}
          </button>
        ))}
        <span />
        {dataset && scope.workspace.role !== "viewer" && (
          <button className="secondary-btn" disabled={busy} onClick={detect}>
            تشخیص یافته‌های دوره
          </button>
        )}
      </div>
      <Notice error={error || results.error} waiting={results.loading || busy} />
      <div className="intel-grid">
        {visible.map((i) => (
          <Card className="intel-card" key={i.id}>
            <div className="intel-top">
              <span className={`severity ${i.finding.severity === "high" ? "red" : "amber"}`}>
                {i.finding.severity === "high" ? "زیاد" : "متوسط"}
              </span>
              <b className="source-badge">{statuses[i.status]}</b>
            </div>
            <h2>{titleOf(i)}</h2>
            <p dir="auto">{i.finding.description}</p>
            <div className="evidence">
              <b>{format(i.finding.evidence.length)} رکورد پشتیبان</b>
              <span>{faDate(i.finding.end)}</span>
            </div>
            <button className="investigate" onClick={() => open(i)}>
              مشاهدهٔ شواهد <Icon name="arrow" />
            </button>
          </Card>
        ))}
      </div>
      {!visible.length && !results.loading && (
        <Card>
          <Empty>یافته‌ای برای این وضعیت ثبت نشده است.</Empty>
        </Card>
      )}
    </div>
  );
}

export function IssuePanel({
  scope,
  issue,
  close,
  changed,
}: {
  scope: Scope;
  issue: Schema["Issue"];
  close: () => void;
  changed: () => void;
}) {
  const [current, setCurrent] = useState(issue);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function patch(status: string) {
    setBusy(true);
    setError("");
    try {
      setCurrent(
        await api<Schema["Issue"]>(
          `${scope.root}/issues/${current.id}`,
          scope.token,
          json({ status }, "PATCH"),
        ),
      );
      changed();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <button className="detail-scrim" aria-label="بستن یافته" onClick={close} />
      <aside className="detail-panel" aria-label="جزئیات یافته">
        <div className="panel-head">
          <span className={`severity ${current.finding.severity === "high" ? "red" : "amber"}`}>
            {statuses[current.status]}
          </span>
          <button className="icon-btn" aria-label="بستن یافته" onClick={close}>
            <Icon name="close" />
          </button>
        </div>
        <h2>{titleOf(current)}</h2>
        <p dir="auto">{current.finding.description}</p>
        <dl className="details">
          {Object.entries(current.finding.supporting_metrics).map(([key, val]) => (
            <div key={key}>
              <dt>{metricLabels[key] ?? key}</dt>
              <dd>{format(val)}</dd>
            </div>
          ))}
        </dl>
        <h3>اقدام پیشنهادی</h3>
        <div className="action-box" dir="auto">
          {current.finding.recommended_action}
        </div>
        <details className="chat-evidence">
          <summary>رکوردهای پشتیبان ({format(current.finding.evidence.length)})</summary>
          <ul>
            {current.finding.evidence.map((e) => (
              <li key={e.record_id}>
                <bdi>{e.record_id}</bdi> · نسخه {format(e.version)}
              </li>
            ))}
          </ul>
        </details>
        {scope.workspace.role !== "viewer" && (
          <label>
            تغییر وضعیت
            <select
              value={current.status}
              disabled={busy}
              onChange={(e) => void patch(e.target.value)}
            >
              {Object.entries(statuses).map(([key, label]) => (
                <option key={key} value={key}>
                  {label}
                </option>
              ))}
            </select>
          </label>
        )}
        <Notice error={error} />
      </aside>
    </>
  );
}

export function Reports({ scope }: { scope: Scope }) {
  const [epoch, setEpoch] = useState(0);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [picked, setPicked] = useState("");
  const choices = ledgers(scope.datasets);
  const ds = choices.find((d) => d.id === picked) ?? choices[0];
  const report = useQuery(
    () => api<Schema["ReportMetadata"][]>(scope.root + "/reports", scope.token),
    [scope.root, scope.token, epoch],
  );
  async function generate() {
    if (!ds) return;
    setBusy(true);
    setError("");
    try {
      await api(scope.root + "/reports", scope.token, json(financialInput(scope, ds)));
      setEpoch((v) => v + 1);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function download(id: string, type: string) {
    setError("");
    try {
      const response = await fetch(`${scope.root}/reports/${id}/export?format=${type}`, {
        headers: { Authorization: `Bearer ${scope.token}` },
      });
      if (!response.ok) throw new Error("دریافت گزارش ناموفق بود.");
      const url = URL.createObjectURL(await response.blob());
      const a = document.createElement("a");
      a.href = url;
      a.download = `kara-report.${type}`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (e) {
      setError((e as Error).message);
    }
  }
  return (
    <div className="page-content">
      <Card className="form-card">
        <Heading title="گزارش‌های مالی" />
        {ds && scope.workspace.role !== "viewer" && (
          <div className="controls">
            <label>
              دفتر مالی
              <select value={ds.id} onChange={(e) => setPicked(e.target.value)}>
                {choices.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.name}
                  </option>
                ))}
              </select>
            </label>
            <button className="primary-btn" disabled={busy} onClick={generate}>
              ایجاد گزارش دوره
            </button>
          </div>
        )}
        <Notice error={error || report.error} waiting={report.loading || busy} />
      </Card>
      <Card className="table-card">
        {report.data?.length ? (
          <div className="data-table-wrap">
            <table>
              <thead>
                <tr>
                  <th>مجموعه‌داده</th>
                  <th>دوره</th>
                  <th>نسخه</th>
                  <th>خروجی</th>
                </tr>
              </thead>
              <tbody>
                {report.data.map((r) => (
                  <tr key={r.id}>
                    <td>
                      {scope.datasets.find((d) => d.id === r.dataset_id)?.name ?? "دفتر مالی"}
                    </td>
                    <td>
                      {faDate(r.start_date)} – {faDate(r.end_date)}
                    </td>
                    <td>{format(r.version)}</td>
                    <td>
                      <button className="secondary-btn" onClick={() => void download(r.id, "pdf")}>
                        PDF
                      </button>{" "}
                      <button className="secondary-btn" onClick={() => void download(r.id, "xlsx")}>
                        Excel
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <Empty>گزارشی ثبت نشده است.</Empty>
        )}
      </Card>
    </div>
  );
}

export function Sources({ scope }: { scope: Scope }) {
  const [target, setTarget] = useState("");
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<Schema["DiscoveryResult"]>();
  const ds = scope.datasets.find((d) => d.id === target) ?? scope.datasets[0];
  async function discover(event: FormEvent) {
    event.preventDefault();
    setError("");
    setBusy(true);
    setResult(undefined);
    try {
      setResult(
        await api<Schema["DiscoveryResult"]>(
          scope.root + "/sources/website-discovery",
          scope.token,
          json({ url }),
        ),
      );
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="page-content">
      <section className="source-hero">
        <div>
          <h2>کشف منابع عمومی وب‌سایت</h2>
          <p>
            سامانه فقط دامنه‌های مجاز را بررسی می‌کند. اطلاعات خصوصی بانک‌ها یا فروشگاه‌ها از طریق این
            صفحه دریافت نمی‌شود.
          </p>
        </div>
        <form className="controls" onSubmit={discover}>
          <label>
            آدرس وب‌سایت
            <input
              type="url"
              dir="ltr"
              required
              placeholder="https://example.com"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
            />
          </label>
          <button className="primary-btn" disabled={busy || scope.workspace.role === "viewer"}>
            بررسی وب‌سایت
          </button>
        </form>
      </section>
      <Notice error={error} waiting={busy} />
      {result && (
        <Card className="form-card">
          <Heading title="نتیجه بررسی" />
          <p dir="ltr">{result.url}</p>
          <ul>
            {result.signals.map((s) => (
              <li key={s}>{s}</li>
            ))}
            {result.recommendations.map((s) => (
              <li key={s}>{s}</li>
            ))}
          </ul>
        </Card>
      )}
      {ds && scope.workspace.role !== "viewer" && (
        <>
          <div className="controls above-content">
            <label>
              مجموعه‌داده مقصد
              <select value={ds.id} onChange={(e) => setTarget(e.target.value)}>
                {scope.datasets.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.name}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <Importer key={ds.id} scope={scope} dataset={ds} refreshed={() => {}} />
        </>
      )}
    </div>
  );
}

export function Integrations({ scope }: { scope: Scope }) {
  const [epoch, setEpoch] = useState(0);
  const [error, setError] = useState("");
  const [secret, setSecret] = useState("");
  const [busy, setBusy] = useState(false);
  const owner = scope.workspace.role === "owner";
  const keys = useQuery(
    () =>
      owner
        ? api<Schema["KeyView"][]>(scope.root + "/integrations/keys", scope.token)
        : Promise.resolve([]),
    [scope.root, scope.token, owner, epoch],
  );
  async function create(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const values = new FormData(e.currentTarget);
    setError("");
    setSecret("");
    setBusy(true);
    try {
      const issued = await api<Schema["KeyIssued"]>(
        scope.root + "/integrations/keys",
        scope.token,
        json({ dataset_id: values.get("dataset"), label: values.get("label") }),
      );
      setSecret(issued.token);
      setEpoch((n) => n + 1);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function revoke(id: string) {
    setError("");
    try {
      await api(scope.root + "/integrations/keys/" + id, scope.token, { method: "DELETE" });
      setSecret("");
      setEpoch((n) => n + 1);
    } catch (e) {
      setError((e as Error).message);
    }
  }
  return (
    <div className="page-content">
      <Card className="form-card">
        <Heading title="دسترسی فقط‌خواندنی" />
        {owner ? (
          <form className="controls" onSubmit={create}>
            <label>
              مجموعه‌داده
              <select name="dataset" required>
                {scope.datasets.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              نام اتصال
              <input name="label" required maxLength={120} />
            </label>
            <button className="primary-btn" disabled={busy || !scope.datasets.length}>
              ساخت کلید
            </button>
          </form>
        ) : (
          <Empty>مدیریت کلیدها در اختیار مالک فضای کاری است.</Empty>
        )}
        <Notice error={error || keys.error} waiting={keys.loading || busy} />
        {secret && (
          <div className="notice">
            <label>
              کلید فقط یک‌بار نمایش داده می‌شود.
              <input value={secret} readOnly dir="ltr" onFocus={(e) => e.currentTarget.select()} />
            </label>
          </div>
        )}
      </Card>
      {keys.data?.map((item) => (
        <Card className="list-item" key={item.id}>
          <span className="activity-icon">
            <Icon name="plug" />
          </span>
          <div>
            <b>{item.label}</b>
            <small>{item.revoked_at ? "لغوشده" : `انقضا: ${faDate(item.expires_at)}`}</small>
          </div>
          {!item.revoked_at && (
            <button className="secondary-btn" onClick={() => void revoke(item.id)}>
              لغو کلید
            </button>
          )}
        </Card>
      ))}
    </div>
  );
}
