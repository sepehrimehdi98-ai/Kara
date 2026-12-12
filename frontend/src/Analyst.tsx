import { useRef, useState } from "react";
import type { FormEvent } from "react";
import { Icon } from "./Icons";
import {
  api,
  currencyName,
  faDate,
  forecastEnd,
  format,
  has,
  json,
  metricLabels,
  useQuery,
} from "./api";
import type { Schema, Scope } from "./api";
import { Empty, Notice } from "./ui";

type Turn = { question: string; reply?: Schema["ChatAnswer"] };
const followups = ["چه ریسکی وجود دارد؟", "چه اقدامی پیشنهاد می‌دهید؟", "رویه چیست؟"];

export function Analyst({ scope, demo }: { scope: Scope; demo: boolean }) {
  const datasets = scope.datasets.filter(
    (d) =>
      has(d, "snapshot_date", "invoice_id") ||
      (has(d, "date", "kind", "amount") && !has(d, "basis")),
  );
  const [picked, setPicked] = useState("");
  const ds =
    datasets.find((d) => d.id === picked) ??
    datasets.find((d) => has(d, "snapshot_date")) ??
    datasets[0];
  const domain = ds && has(ds, "snapshot_date") ? "receivables" : "liquidity";
  const suggested = [
    domain === "receivables" ? "مطالبات معوق چقدر است؟" : "وضعیت نقدینگی چیست؟",
    ...followups,
  ];
  const [turns, setTurns] = useState<Turn[]>([]);
  const [conversation, setConversation] = useState<string>();
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const busyRef = useRef(false);
  const [error, setError] = useState("");
  const [policy, setPolicy] = useState<Schema["PolicyDocument"]>();
  const [advice, setAdvice] = useState<Schema["app__rag__AnalysisResult"]>();
  const [baseline, setBaseline] = useState("");
  const status = useQuery(
    () => api<Record<string, boolean>>(scope.root + "/ai/status", scope.token),
    [scope.root, scope.token],
  );
  const context = ds
    ? {
        dataset_id: ds.id,
        domain,
        as_of: scope.period.end,
        currency: scope.workspace.currency,
        forecast_end: domain === "liquidity" ? forecastEnd(scope.period.end) : null,
      }
    : null;
  async function send(text: string) {
    if (!text.trim() || !context || busyRef.current) return;
    busyRef.current = true;
    setBusy(true);
    setError("");
    setQuestion("");
    setTurns((current) => [...current, { question: text }]);
    try {
      const reply = await api<Schema["ChatAnswer"]>(
        scope.root + "/rag/chat",
        scope.token,
        json({
          question: text,
          ...(conversation
            ? { conversation_id: conversation }
            : { context: { ...context, language: "fa", baseline_as_of: baseline || null } }),
        }),
      );
      setConversation(reply.conversation_id);
      setTurns((current) =>
        current.map((turn, i) => (i === current.length - 1 ? { ...turn, reply } : turn)),
      );
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
      busyRef.current = false;
    }
  }
  async function clear() {
    if (busyRef.current) return;
    if (conversation) {
      try {
        await api(scope.root + "/rag/chat/" + conversation, scope.token, { method: "DELETE" });
      } catch (e) {
        setError((e as Error).message);
      }
    }
    setConversation(undefined);
    setTurns([]);
    setAdvice(undefined);
  }
  async function showPolicy(id: string) {
    setError("");
    try {
      setPolicy(
        await api<Schema["PolicyDocument"]>(
          `${scope.root}/rag/policies/${id}?as_of=${scope.period.end}`,
          scope.token,
        ),
      );
    } catch (e) {
      setError((e as Error).message);
    }
  }
  async function recommend() {
    if (!context || busyRef.current) return;
    busyRef.current = true;
    setBusy(true);
    setError("");
    try {
      setAdvice(
        await api<Schema["app__rag__AnalysisResult"]>(
          scope.root + "/rag/analyze",
          scope.token,
          json({ ...context, request_ai: true }),
        ),
      );
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
      busyRef.current = false;
    }
  }
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void send(question);
  };
  return (
    <div className="ai-layout">
      <aside className="chat-history">
        <button className="primary-btn" disabled={busy} onClick={() => void clear()}>
          <Icon name="plus" /> گفت‌وگوی جدید
        </button>
        <span className="nav-label">پرسش‌های پیشنهادی</span>
        {suggested.map((x) => (
          <button key={x} disabled={busy || !ds} onClick={() => void send(x)}>
            {x}
          </button>
        ))}
      </aside>
      <div className="chat-main">
        <div className="chat-context controls">
          <label>
            مجموعه‌داده
            <select
              aria-label="مجموعه‌داده تحلیلگر"
              value={ds?.id ?? ""}
              disabled={busy}
              onChange={async (e) => {
                const id = e.target.value;
                await clear();
                setPicked(id);
              }}
            >
              <option value="" disabled>
                انتخاب کنید
              </option>
              {datasets.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name}
                </option>
              ))}
            </select>
          </label>
          <span>{faDate(scope.period.end)}</span>
          <label>
            مبنای مقایسه
            <input
              type="date"
              disabled={!!conversation || busy}
              value={baseline}
              onChange={(e) => setBaseline(e.target.value)}
            />
          </label>
          <button className="secondary-btn" disabled={busy} onClick={() => void clear()}>
            گفت‌وگوی جدید
          </button>
          {scope.workspace.role === "owner" && !demo && (
            <button
              className="secondary-btn"
              disabled={busy || !ds || !status.data?.configured}
              onClick={() => void recommend()}
            >
              درخواست پیشنهاد AI
            </button>
          )}
        </div>
        <div className="messages" role="log" aria-live="polite">
          {!ds ? (
            <Empty>یک مجموعه‌داده از قالب مطالبات یا پیش‌بینی نقدینگی ایجاد کنید.</Empty>
          ) : (
            turns.length === 0 && (
              <div className="message ai">
                <span className="ai-avatar">
                  <Icon name="spark" />
                </span>
                <div>
                  <h2>از داده‌های خود بپرسید</h2>
                  <p>
                    مطالبات، ریسک نقدینگی یا رویه‌های مربوط به مجموعه‌داده انتخاب‌شده را بررسی کنید.
                  </p>
                </div>
              </div>
            )
          )}
          {turns.map((turn, i) => (
            <div key={i}>
              <div className="message user">
                <div>
                  <p>{turn.question}</p>
                </div>
              </div>
              {turn.reply && (
                <div className="message ai">
                  <span className="ai-avatar">
                    <Icon name="spark" />
                  </span>
                  <div>
                    <small className="source-badge">{{verified_metrics:"شاخص‌های تطبیق‌یافته با رکوردها",suggestion:"پیشنهاد برای بررسی",policy_reference:"ارجاع به رویه",insufficient:"داده ناکافی",clarification:"نیاز به توضیح"}[turn.reply.verification??"insufficient"]}</small>
                    <p>{turn.reply.answer}</p>
                    {Object.keys(turn.reply.metrics ?? {}).length > 0 && (
                      <div className="answer-card">
                        {Object.entries(turn.reply.metrics ?? {}).map(([key, value]) => (
                          <div key={key}>
                            <small>{metricLabels[key] ?? key}</small>
                            <b>{format(value)}</b>
                            {turn.reply?.changes?.[key] != null && (
                              <small>تغییر: {format(turn.reply.changes[key])}</small>
                            )}
                          </div>
                        ))}
                      </div>
                    )}
                    {!!turn.reply.evidence?.length && (
                      <details className="chat-evidence">
                        <summary>
                          {format(turn.reply.evidence.length)} رکورد پشتیبان •{" "}
                          {currencyName(turn.reply.context.currency)}
                        </summary>
                        <ul>
                          {turn.reply.evidence.map((e) => (
                            <li key={e.record_id}>
                              <bdi>{e.record_id}</bdi> · نسخه {format(e.version)}
                            </li>
                          ))}
                        </ul>
                      </details>
                    )}
                    {turn.reply.policies?.map((p) => (
                      <button
                        className="policy-link"
                        key={p.id}
                        onClick={() => void showPolicy(p.id)}
                      >
                        <Icon name="file" />
                        <span>
                          <b>{p.title}</b>
                          <small>{p.excerpt}</small>
                        </span>
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </div>
          ))}
          {advice && (
            <div className="message ai">
              <span className="ai-avatar">
                <Icon name="spark" />
              </span>
              <div>
                <p>
                  {advice.ai_status === "available"
                    ? "پیشنهاد مدل"
                    : "پیشنهاد مبتنی بر قواعد؛ مدل در دسترس نبود."}
                </p>
                <p>{advice.action?.instruction ?? "در این دوره اقدام پیشنهادی وجود ندارد."}</p>
              </div>
            </div>
          )}
          <Notice error={error} waiting={busy} />
        </div>
        {ds && (
          <div className="suggestions">
            {suggested.map((x) => (
              <button key={x} disabled={busy} onClick={() => void send(x)}>
                {x}
              </button>
            ))}
          </div>
        )}
        <form className="composer" onSubmit={submit}>
          <textarea
            aria-label="پرسش تحلیلگر"
            maxLength={1000}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="درباره داده‌های کسب‌وکارتان بپرسید…"
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                void send(question);
              }
            }}
          />
          <button aria-label="ارسال پرسش" disabled={!ds || busy || !question.trim()}>
            <Icon name="arrow" />
          </button>
          <small>پاسخ به داده‌ها و شواهد مجموعه‌دادهٔ انتخابی استناد می‌کند.</small>
        </form>
      </div>
      {policy && (
        <>
          <button
            className="detail-scrim"
            aria-label="بستن سند"
            onClick={() => setPolicy(undefined)}
          />
          <aside className="detail-panel">
            <div className="panel-head">
              <h2>{policy.title}</h2>
              <button
                className="icon-btn"
                aria-label="بستن سند"
                onClick={() => setPolicy(undefined)}
              >
                <Icon name="close" />
              </button>
            </div>
            <p className="policy-body">{policy.body}</p>
          </aside>
        </>
      )}
    </div>
  );
}
