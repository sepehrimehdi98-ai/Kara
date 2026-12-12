import { Patterns } from "./Patterns";
import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { Icon } from "./Icons";
import { api, apiRoot, faDate, json, monthRange, useQuery } from "./api";
import type { Period, Schema, Scope, Workspace } from "./api";
import { Card, Empty, Notice } from "./ui";
import { Dashboard } from "./Dashboard";
import { DataStudio } from "./DataStudio";
import { Analytics, Intelligence, Integrations, IssuePanel, Reports, Sources } from "./Tools";
import { Analyst } from "./Analyst";

const nav = [
  ["overview", "نمای اجرایی", "تصویر یکپارچهٔ عملکرد کسب‌وکار", "grid"],
  ["data", "استودیوی داده", "ورود و مدیریت رکوردها", "table"],
  ["finance", "هوش مالی", "سودآوری و عملکرد مالی", "chart"],
  ["analytics", "استودیوی تحلیل", "مصورسازی و تحلیل مجموعه‌داده", "layers"],
  ["patterns", "تحلیل الگوها", "تعریف شاخص، روند و شواهد", "chart"],
  ["intelligence", "مرکز هوشمندی", "یافته‌ها و ریسک‌های شناسایی‌شده", "spark"],
  ["ai", "تحلیلگر هوش مصنوعی", "گفت‌وگو با داده‌های کسب‌وکار", "message"],
  ["sources", "منابع داده", "ورود فایل و کشف منابع عمومی", "database"],
  ["reports", "گزارش‌ها", "گزارش‌های مالی و خروجی", "file"],
  ["integrations", "یکپارچه‌سازی‌ها", "کلیدهای دسترسی فقط‌خواندنی", "plug"],
] as const;
type Page = (typeof nav)[number][0];
const activePage = () => nav.find((item) => "#" + item[0] === location.hash)?.[0] ?? "overview";
const demoPeriod = { start: "2026-11-01", end: "2026-11-30" };
const currentPeriod = () => {
  const date = new Date();
  return monthRange(date.getUTCFullYear(), date.getUTCMonth());
};

function SignIn({ loggedIn }: { loggedIn: (token: string) => void }) {
  const [mode, setMode] = useState<"login" | "register" | "verify" | "recover" | "reset">("login");
  const [email, setEmail] = useState("");
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setError("");
    setNote("");
    setBusy(true);
    try {
      if (mode === "verify") {
        await api(
          apiRoot + "/auth/email-verification/confirm",
          undefined,
          json({ token: f.get("code") }),
        );
        setMode("login");
        setNote("ایمیل تأیید شد. وارد شوید.");
      } else if (mode === "recover") {
        await api(apiRoot + "/auth/recovery", undefined, json({ email }));
        setMode("reset");
        setNote("اگر حساب موجود باشد، کد بازیابی برای ایمیل ارسال می‌شود.");
      } else if (mode === "reset") {
        await api(
          apiRoot + "/auth/reset",
          undefined,
          json({ token: f.get("code"), password: f.get("password") }),
        );
        setMode("login");
        setNote("رمز عبور تغییر یافت.");
      } else {
        const response = await api<Schema["Registration"]>(
          apiRoot + "/auth/" + mode,
          undefined,
          json({ email, password: f.get("password") }),
        );
        if (response.token) loggedIn(response.token);
        else if (response.verification_required) {
          setMode("verify");
          await api(apiRoot + "/auth/email-verification/request", undefined, json({ email }));
          setNote("کد تأیید به ایمیل شما ارسال شد.");
        }
      }
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  const title = {
    login: "ورود به فضای کاری",
    register: "ساخت حساب",
    verify: "تأیید ایمیل",
    recover: "بازیابی حساب",
    reset: "انتخاب رمز جدید",
  }[mode];
  return (
    <div className="auth-page">
      <Card className="auth-card">
        <div className="brand">
          <div className="brand-mark">K</div>
          <strong>Kara</strong>
        </div>
        <h1>{title}</h1>
        <form className="stack" onSubmit={submit}>
          {mode !== "verify" && mode !== "reset" && (
            <label>
              ایمیل
              <input
                type="email"
                autoComplete="email"
                dir="ltr"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
              />
            </label>
          )}
          {(mode === "verify" || mode === "reset") && (
            <label>
              کد یک‌بارمصرف
              <input name="code" dir="ltr" required />
            </label>
          )}
          {(mode === "login" || mode === "register" || mode === "reset") && (
            <label>
              رمز عبور
              <input
                name="password"
                dir="ltr"
                type="password"
                autoComplete={mode === "login" ? "current-password" : "new-password"}
                minLength={12}
                required
              />
            </label>
          )}
          <button className="primary-btn" disabled={busy}>
            {title}
          </button>
        </form>
        <Notice error={error} />
        {note && (
          <p className="notice" role="status">
            {note}
          </p>
        )}
        <div className="auth-actions">
          {mode !== "login" && (
            <button className="text-btn" onClick={() => setMode("login")}>
              بازگشت به ورود
            </button>
          )}
          {mode === "login" && (
            <>
              <button className="text-btn" onClick={() => setMode("register")}>
                ساخت حساب
              </button>
              <button className="text-btn" onClick={() => setMode("recover")}>
                رمز را فراموش کرده‌ام
              </button>
              <button className="text-btn" onClick={() => setMode("verify")}>
                کد تأیید دارم
              </button>
            </>
          )}
        </div>
      </Card>
    </div>
  );
}

export default function App() {
  const [token, setToken] = useState(sessionStorage.getItem("kara-token") ?? "");
  const [boot, setBoot] = useState(!token);
  const [demo, setDemo] = useState(sessionStorage.getItem("kara-demo") === "yes");
  const [page, setPage] = useState<Page>(activePage);
  const [theme, setTheme] = useState(localStorage.getItem("kara-theme") ?? "dark");
  const [mobile, setMobile] = useState(false);
  const [collapsed, setCollapsed] = useState(false);
  const [workspace, setWorkspace] = useState("");
  const [version, setVersion] = useState(0);
  const [datasetVersion, setDatasetVersion] = useState(0);
  const [period, setPeriod] = useState<Period>(demo ? demoPeriod : currentPeriod);
  const [dates, setDates] = useState(false);
  const [issue, setIssue] = useState<Schema["Issue"]>();
  const [issueVersion, setIssueVersion] = useState(0);
  const [create, setCreate] = useState(false);
  const [workspaceError, setWorkspaceError] = useState("");
  const [workspaceBusy, setWorkspaceBusy] = useState(false);
  const [online, setOnline] = useState<boolean>();
  function accept(value: string) {
    sessionStorage.setItem("kara-token", value);
    setToken(value);
  }
  function logout() {
    sessionStorage.removeItem("kara-token");
    sessionStorage.removeItem("kara-demo");
    sessionStorage.setItem("kara-no-auto", "yes");
    setToken("");
    setDemo(false);
    setWorkspace("");
    setIssue(undefined);
    setPeriod(currentPeriod());
  }
  useEffect(() => {
    const route = () => {
      setPage(activePage());
      setMobile(false);
    };
    window.addEventListener("hashchange", route);
    window.addEventListener("kara:session-expired", logout);
    return () => {
      window.removeEventListener("hashchange", route);
      window.removeEventListener("kara:session-expired", logout);
    };
  }, []);
  useEffect(() => {
    if (!boot) return;
    let active = true;
    if (sessionStorage.getItem("kara-no-auto")) {
      setBoot(false);
      return;
    }
    fetch("/__kara_showcase")
      .then((r) =>
        r.ok && r.headers.get("content-type")?.includes("application/json") ? r.json() : null,
      )
      .then((data) => {
        if (active && data?.demo && typeof data.token === "string") {
          sessionStorage.setItem("kara-demo", "yes");
          setDemo(true);
          setPeriod(demoPeriod);
          accept(data.token);
        }
      })
      .catch(() => undefined)
      .finally(() => {
        if (active) setBoot(false);
      });
    return () => {
      active = false;
    };
  }, [boot]);
  useEffect(() => {
    let active = true;
    const controller = new AbortController();
    async function check() {
      if (document.hidden) return;
      try {
        const response = await fetch("/ready", {
          signal: AbortSignal.any([controller.signal, AbortSignal.timeout(10000)]),
          cache: "no-store",
        });
        const status = response.ok && (await response.json()).status === "ready";
        if (active) setOnline(status);
      } catch {
        if (active) setOnline(false);
      }
    }
    void check();
    const timer = window.setInterval(check, 60000);
    document.addEventListener("visibilitychange", check);
    return () => {
      active = false;
      controller.abort();
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", check);
    };
  }, []);
  const spaces = useQuery(
    () => (token ? api<Workspace[]>(apiRoot + "/workspaces", token) : Promise.resolve([])),
    [token, version],
  );
  const current = spaces.data?.find((s) => s.id === workspace) ?? spaces.data?.[0];
  const root = current ? `${apiRoot}/workspaces/${current.id}` : "";
  const data = useQuery(
    () =>
      root
        ? api<Schema["DatasetView"][]>(root + "/datasets?limit=100", token)
        : Promise.resolve([]),
    [root, token, datasetVersion],
  );
  const scope: Scope | undefined =
    current && data.data && !data.loading
      ? { token, root, workspace: current, datasets: data.data, period }
      : undefined;
  const details = nav.find((n) => n[0] === page) ?? nav[0];
  function go(target: Page) {
    location.hash = target;
    setPage(target);
    setMobile(false);
  }
  async function createWorkspace(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setWorkspaceError("");
    setWorkspaceBusy(true);
    const values = new FormData(event.currentTarget);
    try {
      const ws = await api<Workspace>(
        apiRoot + "/workspaces",
        token,
        json({
          name: values.get("name"),
          currency: values.get("currency"),
          timezone: "Asia/Tehran",
        }),
      );
      setWorkspace(ws.id);
      setCreate(false);
      setVersion((n) => n + 1);
    } catch (e) {
      setWorkspaceError((e as Error).message);
    } finally {
      setWorkspaceBusy(false);
    }
  }
  function saveDates(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const f = new FormData(event.currentTarget);
    const start = String(f.get("start")),
      end = String(f.get("end"));
    if (start <= end) {
      setPeriod({ start, end });
      setDates(false);
    } else {
      const field = event.currentTarget.elements.namedItem("end") as HTMLInputElement;
      field.setCustomValidity("تاریخ پایان باید بعد از تاریخ شروع باشد.");
      field.reportValidity();
    }
  }
  if (boot || !token)
    return (
      <div className={`app ${theme}`} dir="rtl">
        {boot ? (
          <div className="auth-page">
            <Notice waiting />
          </div>
        ) : (
          <SignIn loggedIn={accept} />
        )}
      </div>
    );
  return (
    <div className={`app ${theme}`} dir="rtl">
      {mobile && (
        <button className="scrim" onClick={() => setMobile(false)} aria-label="بستن منو" />
      )}
      <aside className={`sidebar ${collapsed ? "collapsed" : ""} ${mobile ? "mobile-open" : ""}`}>
        <div className="brand">
          <div className="brand-mark">K</div>
          {!collapsed && <strong>Kara</strong>}
          <button
            className="collapse-btn"
            aria-label="جمع‌کردن نوار کناری"
            onClick={() => setCollapsed(!collapsed)}
          >
            <Icon name="chevron" />
          </button>
        </div>
        <div className="workspace">
          <span className="workspace-logo">{current?.name.includes("فراز") ? "ف" : "ک"}</span>
          {!collapsed && (
            <span>
              <select
                aria-label="فضای کاری"
                value={current?.id ?? ""}
                onChange={(e) => {
                  if (e.target.value === "new") {
                    setCreate(true);
                    setMobile(false);
                  } else {
                    setWorkspace(e.target.value);
                    setIssue(undefined);
                  }
                }}
              >
                <option value="" disabled>
                  فضای کاری
                </option>
                {spaces.data?.map((s) => (
                  <option value={s.id} key={s.id}>
                    {s.name}
                  </option>
                ))}
                <option value="new">+ فضای کاری جدید</option>
              </select>
              <small>{demo ? "داده‌های نمونه" : "فضای کاری شما"}</small>
            </span>
          )}
        </div>
        <nav aria-label="بخش‌های فضای کاری">
          <span className="nav-label">{collapsed ? "•••" : "فضای کاری"}</span>
          {nav.map(([id, label, , icon]) => (
            <button
              key={id}
              title={label}
              aria-label={label}
              aria-current={page === id ? "page" : undefined}
              className={page === id ? "active" : ""}
              onClick={() => go(id)}
            >
              <Icon name={icon} />
              {!collapsed && <span>{label}</span>}
            </button>
          ))}
        </nav>
        <div className="sidebar-footer">
          <div className="sync-state">
            <span className="sync-icon">
              <Icon name="check" />
            </span>
            {!collapsed && (
              <span>
                <b>
                  {online === undefined
                    ? "بررسی اتصال"
                    : online
                      ? "بک‌اند متصل"
                      : "اتصال برقرار نیست"}
                </b>
                <small>{demo ? "محیط آزمایشی" : "فضای کاری"}</small>
              </span>
            )}
          </div>
          <button
            aria-label="تغییر پوسته"
            onClick={() =>
              setTheme((value) => {
                const next = value === "dark" ? "light" : "dark";
                localStorage.setItem("kara-theme", next);
                return next;
              })
            }
          >
            <Icon name={theme === "dark" ? "sun" : "moon"} />
            {!collapsed && <span>{theme === "dark" ? "حالت روشن" : "حالت تیره"}</span>}
          </button>
        </div>
      </aside>
      <div className="shell">
        <header className="topbar">
          <button
            className="icon-btn mobile-menu"
            onClick={() => {
              setCollapsed(false);
              setMobile(true);
            }}
            aria-label="باز کردن منو"
            aria-expanded={mobile}
          >
            <Icon name="menu" />
          </button>
          <div className="page-heading">
            <h1>{details[1]}</h1>
            <p>{details[2]}</p>
          </div>
          <div className="top-actions">
            <button className="date-btn" aria-label="انتخاب دوره" onClick={() => setDates(!dates)}>
              <span className="status-dot" />
              <span>
                {faDate(period.start)} تا {faDate(period.end)}
              </span>
              <Icon name="chevron" />
            </button>
            <button className="icon-btn" aria-label="یافته‌ها" onClick={() => go("intelligence")}>
              <Icon name="bell" />
            </button>
            <button
              className="avatar"
              aria-label="خروج از حساب"
              title="خروج از حساب"
              onClick={async () => {
                try {
                  if (!demo) await api(apiRoot + "/auth/session", token, { method: "DELETE" });
                } finally {
                  logout();
                }
              }}
            >
              ک
            </button>
          </div>
        </header>
        {dates && (
          <form className="controls date-controls" onSubmit={saveDates}>
            <label>
              از تاریخ
              <input name="start" type="date" defaultValue={period.start} required />
            </label>
            <label>
              تا تاریخ
              <input
                name="end"
                type="date"
                defaultValue={period.end}
                required
                onChange={(e) => e.currentTarget.setCustomValidity("")}
              />
            </label>
            <button className="primary-btn">اعمال دوره</button>
          </form>
        )}
        <Notice
          error={spaces.error || data.error}
          waiting={spaces.loading || (Boolean(root) && data.loading)}
        />
        {(create || (spaces.data && !current)) && (
          <div className="page-content">
            <Card className="form-card">
              <h2>ایجاد فضای کاری</h2>
              <form className="controls" onSubmit={createWorkspace}>
                <label>
                  نام فضای کاری
                  <input name="name" required maxLength={120} />
                </label>
                <label>
                  ارز
                  <select name="currency">
                    <option value="IRR">ریال</option>
                    <option value="USD">دلار</option>
                    <option value="EUR">یورو</option>
                  </select>
                </label>
                <button className="primary-btn" disabled={workspaceBusy}>
                  ایجاد
                </button>
                {current && (
                  <button className="secondary-btn" type="button" onClick={() => setCreate(false)}>
                    انصراف
                  </button>
                )}
              </form>
              <Notice error={workspaceError} />
            </Card>
          </div>
        )}
        {scope && !create && (
          <main key={scope.root + page}>
            {page === "overview" && <Dashboard scope={scope} jump={go} open={setIssue} />}
            {page === "finance" && <Dashboard scope={scope} financial jump={go} open={setIssue} />}
            {page === "data" && (
              <DataStudio scope={scope} refresh={() => setDatasetVersion((n) => n + 1)} />
            )}
            {page === "analytics" && <Analytics scope={scope} />}
            {page === "patterns" && <Patterns scope={scope} />}
            {page === "intelligence" && (
              <Intelligence scope={scope} open={setIssue} reload={issueVersion} />
            )}
            {page === "ai" && <Analyst key={period.end} scope={scope} demo={demo} />}
            {page === "sources" && <Sources scope={scope} />}
            {page === "reports" && <Reports scope={scope} />}
            {page === "integrations" &&
              (demo ? (
                <div className="page-content">
                  <Card>
                    <Empty>کلیدهای دسترسی در حساب کاربریِ فضای کاری قابل مدیریت‌اند.</Empty>
                  </Card>
                </div>
              ) : (
                <Integrations scope={scope} />
              ))}
          </main>
        )}
      </div>
      {scope && issue && (
        <IssuePanel
          key={issue.id}
          scope={scope}
          issue={issue}
          close={() => setIssue(undefined)}
          changed={() => setIssueVersion((n) => n + 1)}
        />
      )}
    </div>
  );
}
