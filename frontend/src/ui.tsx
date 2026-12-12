import type { ReactNode } from "react";
import { Icon } from "./Icons";
import { compact, format } from "./api";

export function Card({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <section className={`card ${className}`}>{children}</section>;
}
export function Heading({
  title,
  caption,
  children,
}: {
  title: string;
  caption?: string;
  children?: ReactNode;
}) {
  return (
    <div className="card-head">
      <div>
        {caption && <span className="eyebrow">{caption}</span>}
        <h2>{title}</h2>
      </div>
      {children}
    </div>
  );
}
export function Empty({ children }: { children: ReactNode }) {
  return (
    <div className="empty-state">
      <Icon name="layers" />
      <p>{children}</p>
    </div>
  );
}
export function Notice({ error, waiting }: { error?: string; waiting?: boolean }) {
  if (error)
    return (
      <p className="notice error" role="alert">
        {error}
      </p>
    );
  if (waiting)
    return (
      <p className="notice" role="status">
        در حال دریافت داده…
      </p>
    );
  return null;
}
export function Spark({ points, positive = true }: { points: number[]; positive?: boolean }) {
  if (points.length < 2) return null;
  const min = Math.min(...points),
    span = Math.max(...points) - min || 1;
  const path = points
    .map(
      (point, index) =>
        `${(index * 100) / (points.length - 1)},${40 - ((point - min) * 32) / span}`,
    )
    .join(" ");
  return (
    <svg viewBox="0 0 100 48" className="sparkline" aria-hidden="true">
      <polyline points={path} className={positive ? "positive-line" : "negative-line"} />
    </svg>
  );
}

export type ChartPoint = { label: string; values: number[] };
export function Trend({
  points,
  series,
  kind = "line",
}: {
  points: ChartPoint[];
  series: string[];
  kind?: "line" | "bar";
}) {
  if (!points.length) return <Empty>داده‌ای برای رسم نمودار وجود ندارد.</Empty>;
  const values = points.flatMap((p) => p.values);
  const max = Math.max(0, ...values),
    min = Math.min(0, ...values);
  const span = max - min || 1;
  const x = (index: number) => (points.length === 1 ? 50 : 7 + (index * 86) / (points.length - 1));
  const y = (value: number) => 82 - ((value - min) * 71) / span;
  const colors = ["#8183ff", "#2dd4a8", "#f0ac51"];
  const width = Math.min(8, 65 / points.length / series.length);
  return (
    <>
      <div className="chart-legend">
        {series.map((label, index) => (
          <span key={label}>
            <i style={{ background: colors[index] }} />
            {label}
          </span>
        ))}
      </div>
      <div className="chart-wrap real-chart" dir="ltr">
        <div className="y-labels">
          {[max, min + span * 0.66, min + span * 0.33, min].map((level, index) => (
            <span key={index}>{compact(level)}</span>
          ))}
        </div>
        <svg
          viewBox="0 0 100 88"
          preserveAspectRatio="none"
          className="main-chart"
          role="img"
          aria-label={series.join("، ")}
        >
          <defs>
            <linearGradient id="trend-gradient" x1="0" x2="0" y1="0" y2="1">
              <stop stopColor="#7274ff" stopOpacity=".25" />
              <stop offset="1" stopColor="#7274ff" stopOpacity="0" />
            </linearGradient>
          </defs>
          {[11, 35, 58, 82].map((v) => (
            <line key={v} x1="0" x2="100" y1={v} y2={v} className="grid-line" />
          ))}
          {series.map((label, i) => {
            const line = points.map((p, index) => `${x(index)},${y(p.values[i])}`).join(" ");
            return (
              <g key={label}>
                {kind === "line" && (
                  <>
                    {i === 0 && (
                      <polygon
                        points={`${x(0)},${y(0)} ${line} ${x(points.length - 1)},${y(0)}`}
                        fill="url(#trend-gradient)"
                      />
                    )}
                    <polyline
                      points={line}
                      className="revenue-line"
                      style={{ stroke: colors[i] }}
                    />
                  </>
                )}
                {points.map((p, index) =>
                  kind === "bar" ? (
                    <rect
                      key={index}
                      x={x(index) + (i - series.length / 2) * width}
                      y={Math.min(y(0), y(p.values[i]))}
                      width={width - 0.5}
                      height={Math.abs(y(p.values[i]) - y(0))}
                      fill={colors[i]}
                      opacity=".82"
                    >
                      <title>
                        {p.label}: {format(p.values[i])}
                      </title>
                    </rect>
                  ) : (
                    <circle key={index} cx={x(index)} cy={y(p.values[i])} r=".7" fill={colors[i]}>
                      <title>
                        {p.label}: {format(p.values[i])}
                      </title>
                    </circle>
                  ),
                )}
              </g>
            );
          })}
        </svg>
        <div className="x-labels">
          {points
            .filter((_, i) => i % Math.ceil(points.length / 6) === 0)
            .map((p) => (
              <span key={p.label}>{p.label}</span>
            ))}
        </div>
      </div>
      <details className="chart-data">
        <summary>جدول نمودار</summary>
        <div className="data-table-wrap">
          <table>
            <thead>
              <tr>
                <th>گروه</th>
                {series.map((s) => (
                  <th key={s}>{s}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {points.map((p) => (
                <tr key={p.label}>
                  <th>{p.label}</th>
                  {p.values.map((v, i) => (
                    <td key={i}>{format(v)}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </>
  );
}
