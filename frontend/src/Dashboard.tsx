import { useState } from "react";
import { Icon } from "./Icons";
import {
  api,
  compact,
  currencyName,
  faDate,
  financialInput,
  format,
  isoDate,
  json,
  ledgers,
  metricLabels,
  useQuery,
} from "./api";
import type { Dataset, Period, Schema, Scope } from "./api";
import { Card, Empty, Heading, Notice, Spark, Trend } from "./ui";

const expense = (m: Schema["FinancialMetrics"]) =>
  Number(m.fixed_expenses) + Number(m.variable_expenses) + Number(m.cost_of_sales);
const issueTitles: Record<string, string> = {
  negative_cash_flow: "کسری جریان نقدی",
  revenue_decline: "کاهش درآمد",
  margin_compression: "کاهش حاشیه سود",
  revenue_concentration: "تمرکز درآمد",
  negative_budget_variance: "سود پایین‌تر از بودجه",
  overdue_receivables: "مطالبات سررسیدگذشته",
  projected_cash_below_floor: "ریسک افت ذخیره نقدی",
};
export const titleOf = (issue: Schema["Issue"]) =>
  issueTitles[issue.finding.code] ?? issue.finding.title;
export const statuses: Record<string, string> = {
  open: "باز",
  acknowledged: "تأییدشده",
  investigating: "در بررسی",
  resolved: "حل‌شده",
};

function monthlyRange(end: string, count: number): Period[] {
  const date = new Date(end);
  return Array.from({ length: count }, (_, i) => {
    const year = date.getUTCFullYear(),
      month = date.getUTCMonth() - count + i + 1;
    return {
      start: isoDate(new Date(Date.UTC(year, month, 1))),
      end: i === count - 1 ? end : isoDate(new Date(Date.UTC(year, month + 1, 0))),
    };
  });
}
function monthName(date: string) {
  return new Intl.DateTimeFormat("fa-IR", { month: "short", timeZone: "UTC" }).format(
    new Date(date),
  );
}

function KeyFigures({
  current,
  previous,
  history,
  currency,
}: {
  current: Schema["FinancialMetrics"];
  previous?: Schema["FinancialMetrics"];
  history: Schema["FinancialResult"][];
  currency: string;
}) {
  const figures = [
    {
      label: "درآمد کل",
      value: current.revenue,
      before: previous?.revenue,
      points: history.map((r) => +r.actual.revenue),
    },
    {
      label: "هزینه‌ها",
      value: expense(current),
      before: previous ? expense(previous) : undefined,
      points: history.map((r) => expense(r.actual)),
      invert: true,
    },
    {
      label: "سود خالص",
      value: current.net_profit,
      before: previous?.net_profit,
      points: history.map((r) => +r.actual.net_profit),
    },
    {
      label: "حاشیه سود",
      value: current.net_margin,
      before: previous?.net_margin,
      points: history.map((r) => +(r.actual.net_margin ?? 0)),
      percent: true,
    },
  ];
  return (
    <div className="kpi-grid">
      {figures.map((f) => {
        const change =
          f.before == null || f.value == null ? null : Number(f.value) - Number(f.before);
        const good = change == null || (f.invert ? change <= 0 : change >= 0);
        const relative =
          change == null || !Number(f.before) ? null : (change / Math.abs(Number(f.before))) * 100;
        return (
          <Card key={f.label} className="kpi-card">
            <div className="card-label">{f.label}</div>
            <div className="kpi-main">
              <div>
                <strong>
                  {f.percent
                    ? f.value == null
                      ? "—"
                      : `${format(Number(f.value) * 100)}٪`
                    : compact(f.value)}
                </strong>
                <span className={good ? "pos" : "neg"}>
                  {f.percent
                    ? change == null
                      ? "—"
                      : `${format(change * 100)} واحد درصد`
                    : relative == null
                      ? "—"
                      : `${relative >= 0 ? "↗" : "↘"} ${format(relative)}٪`}
                </span>
              </div>
              <Spark points={f.points} positive={good} />
            </div>
            <small>
              {f.percent
                ? "نسبت سود خالص به درآمد"
                : `${currencyName(currency)} • مقایسه با ماه قبل`}
            </small>
          </Card>
        );
      })}
    </div>
  );
}

function ExpenseMix({ values, currency }: { values: Record<string, string>; currency: string }) {
  const rows = Object.entries(values).filter(([, value]) => Number(value) > 0);
  const total = rows.reduce((acc, [, value]) => acc + Number(value), 0);
  const colors = ["#7476ff", "#2dd4a8", "#e5aa54"];
  let offset = 0;
  const segments = rows.map(([, value], i) => {
    const from = offset;
    offset += (Number(value) / total) * 100;
    return `${colors[i % 3]} ${from}% ${offset}%`;
  });
  return total ? (
    <>
      <div className="donut-row">
        <div className="donut" style={{ background: `conic-gradient(${segments.join(",")})` }}>
          <div>
            <b>{compact(total)}</b>
            <small>{currencyName(currency)}</small>
          </div>
        </div>
        <div className="donut-legend">
          {rows.map(([key, value], i) => (
            <span key={key}>
              <i style={{ background: colors[i % 3] }} />
              {metricLabels[key] ?? key}
              <b>{format((Number(value) / total) * 100)}٪</b>
            </span>
          ))}
        </div>
      </div>
      <div className="divider" />
      {rows.map(([key, value], i) => (
        <div className="progress-item" key={key}>
          <div>
            <span>{metricLabels[key] ?? key}</span>
            <b>{compact(value)}</b>
          </div>
          <div className="progress">
            <i style={{ width: `${(Number(value) / total) * 100}%`, background: colors[i % 3] }} />
          </div>
        </div>
      ))}
    </>
  ) : (
    <Empty>هزینه‌ای در دوره ثبت نشده است.</Empty>
  );
}

export function Dashboard({
  scope,
  financial = false,
  jump,
  open,
}: {
  scope: Scope;
  financial?: boolean;
  jump: (page: "intelligence" | "data" | "ai") => void;
  open: (issue: Schema["Issue"]) => void;
}) {
  const available = ledgers(scope.datasets);
  const [picked, setPicked] = useState("");
  const [kind, setKind] = useState<"line" | "bar">("line");
  const [count, setCount] = useState(6);
  const dataset: Dataset | undefined = available.find((d) => d.id === picked) ?? available[0];
  const periods = monthlyRange(scope.period.end, count);
  const state = useQuery(async () => {
    if (!dataset) return null;
    const run = (period: Period) =>
      api<Schema["FinancialResult"]>(
        scope.root + "/financial/summary",
        scope.token,
        json(financialInput(scope, dataset, period)),
      );
    const cache = new Map<string, ReturnType<typeof run>>();
    const summary = (period: Period) => {
      const key = period.start + "/" + period.end;
      const request = cache.get(key) ?? run(period);
      cache.set(key, request);
      return request;
    };
    const [main, monthly] = await Promise.all([summary(scope.period), Promise.all(periods.map(summary))]);
    return { main, monthly };
  }, [
    scope.root,
    scope.token,
    scope.period.start,
    scope.period.end,
    dataset?.id,
    count,
    scope.workspace.currency,
  ]);
  const issues = useQuery(
    () => api<Schema["Issue"][]>(scope.root + "/issues", scope.token),
    [scope.root, scope.token],
  );
  const events = useQuery(
    () =>
      scope.workspace.role === "owner" || scope.workspace.role === "administrator"
        ? api<Schema["AuditEvent"][]>(scope.root + "/audit", scope.token)
        : Promise.resolve([]),
    [scope.root, scope.token, scope.workspace.role],
  );
  const result = state.data;
  const history = result?.monthly ?? [];
  const matchingIssues = (issues.data ?? []).filter(
    (i) =>
      i.status !== "resolved" &&
      i.finding.end >= scope.period.start &&
      i.finding.start <= scope.period.end,
  );
  return (
    <div className="page-content">
      {available.length > 1 && (
        <div className="controls above-content">
          <label>
            دفتر مالی
            <select value={dataset?.id} onChange={(e) => setPicked(e.target.value)}>
              {available.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.name}
                </option>
              ))}
            </select>
          </label>
        </div>
      )}
      {!financial && (
        <div className="briefing">
          <div className="brief-icon">
            <Icon name="spark" />
          </div>
          <div>
            <span className="eyebrow">بریفینگ عملکرد</span>
            <p>
              {matchingIssues[0]
                ? `${titleOf(matchingIssues[0])} • ${format(matchingIssues.length)} یافته باز در دورهٔ انتخابی`
                : "یافتهٔ بازی در دورهٔ انتخابی ثبت نشده است."}
            </p>
          </div>
          <button onClick={() => jump("intelligence")}>
            بررسی یافته‌ها <Icon name="arrow" />
          </button>
        </div>
      )}
      <Notice error={state.error} waiting={state.loading} />
      {!dataset && (
        <Card>
          <Empty>
            برای شروع یک مجموعه‌داده از قالب دفتر مالی بسازید.{" "}
            <button className="text-btn" onClick={() => jump("data")}>
              رفتن به استودیوی داده
            </button>
          </Empty>
        </Card>
      )}
      {result &&
        (result.main.actual.evidence.length ? (
          <>
            <KeyFigures
              current={result.main.actual}
              previous={history.at(-2)?.actual}
              history={history}
              currency={result.main.currency}
            />
            <div className="overview-grid">
              <Card className="performance-card">
                <Heading title="درآمد و هزینه" caption="روند ماهانه">
                  <div className="segmented">
                    <button className={count === 3 ? "selected" : ""} onClick={() => setCount(3)}>
                      ۳ ماه
                    </button>
                    <button className={count === 6 ? "selected" : ""} onClick={() => setCount(6)}>
                      ۶ ماه
                    </button>
                    <button
                      aria-label="تغییر نوع نمودار"
                      onClick={() => setKind(kind === "line" ? "bar" : "line")}
                    >
                      <Icon name="chart" />
                    </button>
                  </div>
                </Heading>
                <Trend
                  kind={kind}
                  series={["درآمد", "هزینه"]}
                  points={history.flatMap((r, i) =>
                    r.actual.evidence.length
                      ? [
                          {
                            label: monthName(periods[i].start),
                            values: [+r.actual.revenue, expense(r.actual)],
                          },
                        ]
                      : [],
                  )}
                />
              </Card>
              <Card className="department-card">
                <Heading title="ترکیب هزینه‌ها" caption={currencyName(result.main.currency)} />
                <ExpenseMix
                  values={result.main.actual.expense_distribution}
                  currency={result.main.currency}
                />
              </Card>
              {financial ? (
                <Card className="insights-card">
                  <Heading title="عملکرد و بودجه" />
                  <div className="data-table-wrap">
                    <table>
                      <thead>
                        <tr>
                          <th>شاخص</th>
                          <th>عملکرد</th>
                          <th>بودجه</th>
                          <th>پیش‌بینی</th>
                        </tr>
                      </thead>
                      <tbody>
                        {(["revenue", "net_profit", "cash_flow"] as const).map((key) => (
                          <tr key={key}>
                            <th>{metricLabels[key]}</th>
                            <td>{compact(result.main.actual[key])}</td>
                            <td>
                              {result.main.budget.evidence.length
                                ? compact(result.main.budget[key])
                                : "—"}
                            </td>
                            <td>
                              {result.main.forecast.evidence.length
                                ? compact(result.main.forecast[key])
                                : "—"}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </Card>
              ) : (
                <Card className="insights-card">
                  <Heading title="ریسک‌ها و یافته‌ها" caption="نیازمند توجه">
                    <button className="text-btn card-action" onClick={() => jump("intelligence")}>
                      مشاهده همه
                    </button>
                  </Heading>
                  <Notice error={issues.error} />
                  <div className="insight-list">
                    {matchingIssues.length ? (
                      matchingIssues.slice(0, 4).map((i) => (
                        <button key={i.id} className="insight-row" onClick={() => open(i)}>
                          <span
                            className={`severity ${i.finding.severity === "high" ? "red" : "amber"}`}
                          >
                            {i.finding.severity === "high" ? "زیاد" : "متوسط"}
                          </span>
                          <span className="insight-copy">
                            <b>{titleOf(i)}</b>
                            <small>{format(i.finding.evidence.length)} رکورد پشتیبان</small>
                          </span>
                          <Icon name="chevron" />
                        </button>
                      ))
                    ) : (
                      <Empty>یافته‌ای برای این دوره وجود ندارد.</Empty>
                    )}
                  </div>
                </Card>
              )}
              <Card className="activity-card">
                <Heading title="فعالیت‌های اخیر" />
                <Notice error={events.error} />
                {(events.data ?? []).slice(0, 4).map((event) => (
                  <div className="activity" key={event.id}>
                    <span className="activity-icon">
                      <Icon name="database" />
                    </span>
                    <span>
                      <b>
                        {event.action.startsWith("records")
                          ? "ثبت داده"
                          : event.action.startsWith("report")
                            ? "گزارش مدیریتی"
                            : event.action.startsWith("issue")
                              ? "یافته تحلیلی"
                              : event.action.startsWith("dataset")
                                ? "مجموعه‌داده"
                                : "فعالیت فضای کاری"}
                      </b>
                      <small dir="ltr">{event.action}</small>
                    </span>
                    <time>{faDate(event.occurred_at)}</time>
                  </div>
                ))}
                {events.data?.length === 0 && <Empty>فعالیتی برای نمایش وجود ندارد.</Empty>}
              </Card>
            </div>
          </>
        ) : (
          <Card>
            <Empty>در دورهٔ انتخاب‌شده دادهٔ مالی واقعی وجود ندارد.</Empty>
          </Card>
        ))}
    </div>
  );
}
