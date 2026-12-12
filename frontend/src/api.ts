import { useEffect, useState } from "react";
import type { components } from "../../contracts/api";

export type Schema = components["schemas"];
export type Dataset = Schema["DatasetView"];
export type Workspace = Schema["WorkspaceView"];
export type Period = { start: string; end: string };
export type Scope = {
  token: string;
  root: string;
  workspace: Workspace;
  datasets: Dataset[];
  period: Period;
};
export const apiRoot = "/api/v1";

export const json = (body: unknown, method = "POST"): RequestInit => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export async function api<T>(url: string, token?: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const response = await fetch(url, { ...init, headers });
  if (!response.ok) {
    if (response.status === 401 && token) window.dispatchEvent(new Event("kara:session-expired"));
    const error = await response.json().catch(() => null);
    throw new Error(
      typeof error?.detail === "string" ? error.detail : `خطای سرور (${response.status})`,
    );
  }
  if (response.status === 204) return undefined as T;
  return response.json();
}

export function useQuery<T>(
  load: () => Promise<T>,
  dependencies: readonly unknown[],
): { data?: T; error?: string; loading: boolean } {
  const queryKey = JSON.stringify(dependencies);
  const [state, setState] = useState<{ key: string; data?: T; error?: string; loading: boolean }>({
    key: queryKey,
    loading: true,
  });
  useEffect(() => {
    let current = true;
    setState({ key: queryKey, loading: true });
    load()
      .then((data) => {
        if (current) setState({ key: queryKey, data, loading: false });
      })
      .catch((error) => {
        if (current) setState({ key: queryKey, error: error.message, loading: false });
      });
    return () => {
      current = false;
    };
  }, [queryKey]);
  return state.key === queryKey ? state : { loading: true };
}

export const has = (dataset: Dataset, ...keys: string[]) =>
  keys.every((key) => dataset.fields.some((f) => f.key === key));
export const ledgers = (datasets: Dataset[]) =>
  datasets.filter((d) => has(d, "date", "amount", "currency", "kind", "basis"));
const number = new Intl.NumberFormat("fa-IR", { maximumFractionDigits: 2 });
export const format = (value: string | number | null | undefined) =>
  value == null ? "—" : number.format(Number(value));
export const compact = (value: string | number | null | undefined) => {
  if (value == null) return "—";
  const x = Number(value);
  return Math.abs(x) >= 1e9
    ? `${format(x / 1e9)} میلیارد`
    : Math.abs(x) >= 1e6
      ? `${format(x / 1e6)} میلیون`
      : format(x);
};
export const currencyName = (code: string) => (code === "IRR" ? "ریال" : code);
export const faDate = (value: string) =>
  new Intl.DateTimeFormat("fa-IR", { timeZone: "UTC", dateStyle: "medium" }).format(
    new Date(`${value.slice(0, 10)}T00:00:00Z`),
  );
export const isoDate = (date: Date) => date.toISOString().slice(0, 10);
export const monthRange = (year: number, month: number): Period => ({
  start: isoDate(new Date(Date.UTC(year, month, 1))),
  end: isoDate(new Date(Date.UTC(year, month + 1, 0))),
});
export const forecastEnd = (date: string) =>
  isoDate(new Date(new Date(date).getTime() + 30 * 86400000));

export function financialInput(scope: Scope, dataset: Dataset, period = scope.period) {
  return {
    dataset_id: dataset.id,
    currency: scope.workspace.currency,
    department_field: has(dataset, "department") ? "department" : null,
    ...period,
  };
}

export const metricLabels: Record<string, string> = {
  revenue: "درآمد",
  fixed_expense: "هزینه ثابت",
  variable_expense: "هزینه متغیر",
  fixed_expenses: "هزینه ثابت",
  variable_expenses: "هزینه متغیر",
  cost_of_sales: "بهای تمام‌شده",
  gross_profit: "سود ناخالص",
  net_profit: "سود خالص",
  cash_flow: "جریان نقدی",
  overdue_amount: "مبلغ معوق",
  overdue_count: "تعداد فاکتور معوق",
  open_amount: "مانده باز",
  opening_balance: "مانده آغازین",
  projected_end_balance: "پایان دوره",
  minimum_projected_cash: "کمترین مانده",
  threshold: "آستانه",
};
