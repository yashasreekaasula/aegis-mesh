import Fleet, { loadFleet } from "./Fleet";
import React, { useEffect, useState, useRef } from "react";
import { createRoot } from "react-dom/client";
import {
  Activity,
  ArrowRight,
  Bot,
  Boxes,
  Check,
  CheckCircle2,
  ChevronRight,
  Clock3,
  Download,
  FileSearch,
  FlaskConical,
  Grid2X2,
  History,
  Inbox,
  Layers3,
  LockKeyhole,
  LogOut,
  Menu,
  Plug,
  Plus,
  RefreshCw,
  ShieldCheck,
  ShieldEllipsis,
  Timer,
  Waypoints,
  X,
  Zap,
  ChartNoAxesCombined,
  CircleHelp,
} from "lucide-react";
import "@fontsource-variable/inter";
import "@fontsource/ibm-plex-mono/latin-400.css";
import "./style.css";

const pages = [
  ["Overview", Grid2X2],
  ["Approvals", Inbox],
  ["Executions", History],
  ["Agents", Bot],
  ["Policies", ShieldCheck],
  ["Research", FlaskConical],
];
const labels = {
  analysis: "Analyst",
  execution: "Executor",
  research: "Researcher",
  supervisor: "Supervisor",
  verify: "Verifier",
  invoke_tool: "Tool runtime",
  external: "External agent",
};
const roles = {
  analysis: ChartNoAxesCombined,
  execution: Zap,
  research: FileSearch,
  supervisor: Waypoints,
  verify: ShieldCheck,
  invoke_tool: Boxes,
  external: Plug,
};
const reasons = {
  external_operation: "A connected agent needs permission for this operation.",
  protected_tool: "Policy requires approval before this tool can run.",
  requested_review: "The requester selected manual review for every step.",
  risk_threshold: "Estimated risk reached the 85% review threshold.",
  outside_allowlist: "This operation is outside the external allowlist.",
};
const nice = (s) => s?.replaceAll("_", " ");
const short = (s) => s.slice(0, 8);
const time = (s) => new Date(s).toLocaleTimeString("en-GB");
const duration = (n) =>
  n == null
    ? "—"
    : n >= 1000
      ? (n / 1000).toFixed(1) + " s"
      : Math.round(n) + " ms";
const pct = (n) => Math.round(n * 100) + "%";
const op = (r) => r?.trace.findLast((x) => x.tool)?.tool;
const worker = (r) =>
  r?.trace.findLast((x) =>
    ["analysis", "execution", "research"].includes(x.agent),
  )?.agent;
const color = (s) =>
  ["completed", "ok", "succeeded", "approved"].includes(s)
    ? "green"
    : ["pending", "waiting"].includes(s)
      ? "orange"
      : ["claimed", "running"].includes(s)
        ? "blue"
        : "red";
function Badge({ state }) {
  return (
    <span className={"badge " + color(state)}>
      <i />
      {nice(state)}
    </span>
  );
}
export function Mark() {
  return (
    <div className="brand">
      <svg
        width="34"
        height="38"
        viewBox="0 0 36 40"
        fill="none"
        stroke="currentColor"
        strokeWidth="2.7"
        strokeLinejoin="round"
      >
        <path d="M18 3 33 9v10q-1 10-15 18Q4 29 3 19V9Z" />
        <path d="m8 25 10-15 10 15M12 20h12l-6 9Z" />
      </svg>
      AEGIS<span>MESH</span>
    </div>
  );
}
async function request(token, route, body) {
  const response = await fetch("/api/v1/" + route, {
    method: body ? "POST" : "GET",
    headers: {
      Authorization: "Bearer " + token,
      "Content-Type": "application/json",
    },
    body: body ? JSON.stringify(body) : undefined,
    cache: "no-store",
    redirect: "error",
  });
  if (!response.ok)
    throw Error(
      {
        401: "Check your access token.",
        403: "Permission denied.",
        409: "This action has expired or already been reviewed.",
        503: "Supervision is unavailable. Check the database and policy.",
        429: "Request limit reached. Please wait a minute.",
      }[response.status] ||
        nice((await response.json()).detail) ||
        "Request failed.",
    );
  return response.json();
}
function App() {
  const [session, enter] = useState(null),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  async function login(e) {
    e.preventDefault();
    const key = e.target.elements.token.value.trim();
    setBusy(true);
    setError("");
    try {
      enter({ token: key, initial: await loadFleet(key) });
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }
  if (session)
    return (
      <Fleet
        {...session}
        leave={() => enter(null)}
        mark={<Mark />}
        lab={async (back) => {
          const initial = await request(session.token, "supervision");
          const tools = await request(session.token, "tools");
          return (
            <Console
              initial={initial}
              tools={tools}
              token={session.token}
              leave={() => enter(null)}
              back={back}
            />
          );
        }}
      />
    );
  return (
    <div className="login">
      <div>
        <Mark />
        <div className="auth">
          <div className="eyebrow">SECURE WORKSPACE</div>
          <h1>Agent supervision</h1>
          <p>
            Review tool requests, follow agent decisions and inspect execution
            traces.
          </p>
          <form onSubmit={login}>
            <label>
              Access token
              <input
                name="token"
                type="password"
                placeholder="Workspace access token"
                required
                autoComplete="off"
              />
            </label>
            {error && <p className="error">{error}</p>}
            <button className="primary" disabled={busy}>
              {busy ? "Connecting…" : "Open workspace"} <ArrowRight />
            </button>
          </form>
          <small>
            <LockKeyhole /> Your token stays in this tab’s memory.
          </small>
        </div>
      </div>
    </div>
  );
}

export function Console({ token, initial, tools, leave, back }) {
  const [data, set] = useState(initial),
    [page, nav] = useState(0),
    [panel, show] = useState(""),
    [menu, expand] = useState(false),
    [offline, warn] = useState(""),
    [message, notify] = useState(""),
    [results, store] = useState({}),
    [report, load] = useState(),
    [now, tick] = useState(Date.now()),
    [busy, setBusy] = useState(false);
  const seq = useRef(0);
  async function refresh() {
    const id = ++seq.current;
    try {
      let snap = await request(token, "supervision");
      if (id === seq.current) {
        set(snap);
        warn("");
      }
    } catch (e) {
      if (id === seq.current) warn(e.message);
    }
  }
  useEffect(() => {
    const id = setInterval(refresh, 3000);
    const timer = setInterval(() => tick(Date.now()), 1000);
    return () => {
      clearInterval(id);
      clearInterval(timer);
    };
  }, []);
  useEffect(() => {
    if (page === 5 && !report)
      request(token, "research")
        .then(load)
        .catch((e) => notify(e.message));
  }, [page]);
  useEffect(() => {
    if (!message) return;
    let id = setTimeout(() => notify(""), 6400);
    return () => clearTimeout(id);
  }, [message]);
  const { executions: runs, checkpoints: checks, role } = data,
    can = role === "operator" && !offline;
  const queue = checks.filter((c) => c.state === "pending"),
    current = queue[0],
    focus =
      runs.find(
        (r) =>
          r.execution_id ===
          queue.find((c) => c.origin === "internal")?.execution_id,
      ) || runs[0];
  const selected = runs.find((r) => r.execution_id === panel);
  const go = (i) => {
    nav(i);
    expand(false);
    show("");
    window.scrollTo(0, 0);
  };
  async function decide(id, decision) {
    if (!can || busy) return;
    setBusy(true);
    try {
      await request(token, "reviews/" + id, { decision });
      notify(
        decision === "approved"
          ? "Approved for a single invocation."
          : "Denied. The operation was stopped.",
      );
    } catch (e) {
      notify(e.message);
    } finally {
      await refresh();
      setBusy(false);
    }
  }
  async function start(task) {
    show("");
    go(0);
    notify("Run submitted. Watch the approval queue.");
    try {
      let result = await request(token, "tasks", task);
      store((prev) => ({
        ...prev,
        [result.execution_id]: result.observations,
      }));
      notify("Run completed. Select it to view the checked output.");
    } catch (e) {
      notify(e.message);
    } finally {
      refresh();
    }
  }
  const review = (c) => (
    <Review key={c.id} {...{ c, now, can, decide, busy, show }} />
  );
  return (
    <div className="shell">
      {menu && <div className="shade" onClick={() => expand(false)} />}
      <aside className={menu ? "open" : ""}>
        <Mark />
        <div className="navlabel">WORKSPACE</div>
        {pages.map(([title, Icon], i) => (
          <React.Fragment key={title}>
            {i === 4 && <div className="navlabel">GOVERNANCE</div>}
            <button
              className={page === i ? "chosen" : ""}
              onClick={() => go(i)}
            >
              <Icon />
              {title}
              {i === 1 && queue.length > 0 && <b>{queue.length}</b>}
            </button>
          </React.Fragment>
        ))}
        <div className="spacer" />
        <button onClick={back}>
          <Layers3 />
          Connected agents
        </button>
        <button onClick={() => show("connect")}>
          <Plug />
          Connect agent
        </button>
        <a href="/docs" target="_blank" rel="noreferrer">
          <CircleHelp />
          API reference
        </a>
        <div className="identity">
          <div className="avatar">{role === "operator" ? "OP" : "AU"}</div>
          <div>
            <strong>{role}</strong>
            <small>Local workspace</small>
          </div>
          <button title="Sign out" onClick={leave}>
            <LogOut />
          </button>
        </div>
      </aside>
      <div className="workspace">
        <header>
          <button title="Navigation" onClick={() => expand(true)}>
            <Menu />
          </button>
          <Layers3 />
          Workspace
          <ChevronRight />
          <strong>{pages[page][0]}</strong>
          <div className="spacer" />
          <span className={offline ? "disconnected" : "live"}>
            <i />
            {offline ? "Disconnected" : "Live"}
          </span>
          <span className="clock">{time(now)}</span>
          <button title="Refresh" onClick={refresh}>
            <RefreshCw />
          </button>
        </header>
        <main>
          {offline && (
            <p role="alert" className="error">
              Last known state · {offline}
            </p>
          )}
          <div className="heading">
            <div>
              <h1>
                {
                  [
                    "Agent supervision",
                    "Approval queue",
                    "Execution history",
                    "Agent activity",
                    "Review policies",
                    "Research results",
                  ][page]
                }
              </h1>
              <p>
                {
                  [
                    "Monitor workflows and intervene before tools run.",
                    "Review each request before its three-minute deadline.",
                    "Inspect the latest 100 LangGraph runs.",
                    "Roles and tools observed in recent runs.",
                    "Server-enforced controls for this workspace.",
                    "Offline benchmark results, separate from live telemetry.",
                  ][page]
                }
              </p>
            </div>
            {can && (
              <button
                className="primary"
                onClick={() => show(page === 3 ? "connect" : "new")}
              >
                <Plus />
                {page === 3 ? "Connect agent" : "New run"}
              </button>
            )}
          </div>
          {page === 0 && (
            <>
              <Metrics {...{ runs, checks, queue, go }} />
              <div className="split">
                <MapView
                  run={focus}
                  pending={queue.some(
                    (c) => c.execution_id === focus?.execution_id,
                  )}
                  show={show}
                />
                <section className="queue">
                  <div className="title">
                    <h2>Approval queue</h2>
                    <b>{queue.length}</b>
                    <button onClick={() => go(1)}>
                      View all <ArrowRight />
                    </button>
                  </div>
                  {current ? (
                    review(current)
                  ) : (
                    <div className="empty">
                      <ShieldCheck />
                      <h2>All caught up</h2>
                      <p>No requests awaiting approval.</p>
                      {can && (
                        <button onClick={() => show("connect")}>
                          Connect an agent <ArrowRight />
                        </button>
                      )}
                    </div>
                  )}
                </section>
              </div>
            </>
          )}
          {page === 1 && (
            <>
              {queue.length ? (
                <div className="cards">
                  {queue.map((c) => (
                    <section key={c.id}>{review(c)}</section>
                  ))}
                </div>
              ) : (
                <section className="empty">
                  <CheckCircle2 />
                  No pending decisions
                </section>
              )}
              <section>
                <div className="title">
                  <h2>Review history</h2>
                </div>
                {checks
                  .filter((c) => c.state !== "pending")
                  .map((c) => (
                    <div key={c.id} className="line">
                      <code>{time(c.created_at)}</code>
                      <strong>{c.operation}</strong>
                      <span>{nice(c.reason)}</span>
                      <code>{short(c.execution_id)}</code>
                      <Badge state={c.state} />
                    </div>
                  ))}
              </section>
            </>
          )}
          {(page === 0 || page === 2) && (
            <Executions
              {...{ runs, show, queue, go }}
              brief={page === 0}
              key={page}
            />
          )}
          {page === 3 && (
            <div className="cards">
              {Object.entries(roles).map(([key, Icon]) => (
                <section key={key} className="pad">
                  <div className="row">
                    <Icon />
                    <h2>{labels[key]}</h2>
                  </div>
                  <p>
                    {{
                      supervisor: "Plans and delegates each step",
                      verify: "Checks results before handoff",
                      invoke_tool: "Runs authorized tools after review",
                      external: "Cooperative Python client",
                    }[key] ||
                      Object.keys(tools)
                        .filter((t) => tools[t].role === key)
                        .join(" · ")}
                  </p>
                  <strong>
                    {key === "external"
                      ? checks.filter((c) => c.origin === "external").length +
                        " requests"
                      : runs
                          .flatMap((r) => r.trace)
                          .filter((t) => t.agent === key).length +
                        " recorded steps"}
                  </strong>
                </section>
              ))}
            </div>
          )}
          {page === 4 && (
            <section className="pad">
              <h2>Tool permissions</h2>
              <p>
                Operators review protected tools. Auditors can only inspect
                activity. Explicit review or a configured risk score of at least
                85% also pauses execution.
              </p>
              {Object.entries(tools).map(([name, t]) => (
                <div className="line" key={name}>
                  <code>{name}</code>
                  <span>{labels[t.role]}</span>
                  <strong>
                    {data.protected.includes(name)
                      ? "Mandatory review"
                      : "Standard checks"}
                  </strong>
                </div>
              ))}
              <h2>External operations</h2>
              <p>
                {data.external.length
                  ? "Always require approval · " + data.external.join(", ")
                  : "All blocked. No external operations are enabled."}
              </p>
              <p>
                Unlisted operations are denied. Grants expire after 180 seconds
                and can be claimed once.
              </p>
            </section>
          )}
          {page === 5 && report && <Research report={report} />}
        </main>
      </div>
      {panel && (
        <Drawer close={() => show("")}>
          {panel === "new" ? (
            <NewRun {...{ tools, start, data }} />
          ) : panel === "connect" ? (
            <Connect data={data} />
          ) : selected ? (
            <Inspect
              run={selected}
              result={results[panel]}
              checks={checks.filter((c) => c.execution_id === panel)}
              review={review}
            />
          ) : (
            <p>Run outside the current history.</p>
          )}
        </Drawer>
      )}
      {message && (
        <div className="toast" role="status">
          {message}
          <button title="Dismiss" onClick={() => notify("")}>
            <X />
          </button>
        </div>
      )}
    </div>
  );
}
function Metrics({ runs, checks, queue, go }) {
  const done = runs.filter((r) => r.status === "completed"),
    closed = runs.filter((r) => r.finished_at),
    verified = runs
      .flatMap((r) => r.trace)
      .filter((s) => s.agent === "verify" && s.status === "ok");
  const metrics = [
    ["Total runs", runs.length, "Latest 100 runs", Activity, "blue", 2],
    [
      "Completion rate",
      closed.length ? pct(done.length / closed.length) : "—",
      done.length + " of " + closed.length + " finished",
      CheckCircle2,
      "green",
      2,
    ],
    [
      "Verified steps",
      verified.length,
      "Passed output checks",
      ShieldCheck,
      "purple",
      3,
    ],
    [
      "Pending review",
      queue.length,
      checks.filter((c) => c.state === "denied").length + " denied in history",
      Clock3,
      "orange",
      1,
    ],
  ];
  return (
    <div className="metrics">
      {metrics.map(([name, n, sub, Icon, tone, to]) => (
        <button key={name} onClick={() => go(to)}>
          <span className={"tile " + tone}>
            <Icon />
          </span>
          <div>
            <strong>{name}</strong>
            <h3>{n}</h3>
            <small>{sub}</small>
          </div>
        </button>
      ))}
    </div>
  );
}

function MapView({ run, pending, show }) {
  const picked = worker(run),
    past = run?.trace.some((t) => t.agent === "verify");
  const node = (type, x, y) => {
    const Icon = type === "gate" ? ShieldEllipsis : roles[type];
    const active =
      type === "gate"
        ? !!picked
        : type === "verify"
          ? past
          : run?.trace.some((t) => t.agent === type);
    const mode = type === "gate" && pending ? "hold" : active ? "visited" : "";
    return (
      <div
        key={type}
        style={{ left: x + "%", top: y + "%" }}
        className={"node " + mode}
      >
        <span>
          <Icon />
        </span>
        {type === "gate" ? "Review" : labels[type]}
      </div>
    );
  };
  return (
    <section className="map">
      <div className="title">
        <h2>Agent flow</h2>
        {run && (
          <button className="runlink" onClick={() => show(run.execution_id)}>
            #{short(run.execution_id)} <ChevronRight />
          </button>
        )}
      </div>
      <div className="graph">
        <svg
          viewBox="0 0 600 240"
          preserveAspectRatio="none"
          aria-hidden="true"
        >
          {["research", "analysis", "execution"].map((role, i) => {
            const y = [36, 120, 204][i],
              active = run?.trace.some((t) => t.agent === role);
            return (
              <path
                key={role}
                className={active ? "on" : ""}
                d={
                  "M66 120 H118 C156 120 139 " +
                  y +
                  " 176 " +
                  y +
                  " H270 C308 " +
                  y +
                  " 289 120 329 120 H374"
                }
              />
            );
          })}
          <path className={past ? "on" : ""} d="M374 120H534" />
        </svg>
        {node("supervisor", 11, 50)}
        {node("research", 37, 15)}
        {node("analysis", 37, 50)}
        {node("execution", 37, 85)}
        {node("gate", 62.3, 50)}
        {node("verify", 89, 50)}
      </div>
      <div className="legend">
        <span>
          <i />
          Visited
        </span>
        <span>
          <i />
          Waiting
        </span>
        <span>
          <i />
          Idle
        </span>
        <div className="spacer" />
        {run ? (
          <Badge state={pending ? "waiting" : run.status} />
        ) : (
          <small>No runs</small>
        )}
      </div>
    </section>
  );
}

function Review({ c, now, can, decide, busy, show }) {
  const [confirm, set] = useState("");
  const seconds = Math.max(
    0,
    Math.min(180, Math.ceil((Date.parse(c.expires_at) - now) / 1000)),
  );
  return (
    <div className="review">
      <div className="row">
        <span className="tile orange">
          <ShieldEllipsis />
        </span>
        <div>
          <h2>{c.operation}</h2>
          <small>
            {labels[c.agent]} · {c.origin}
          </small>
        </div>
        <div className="spacer" />
        <span className="time">
          <Timer />
          {Math.floor(seconds / 60)}:{String(seconds % 60).padStart(2, "0")}
        </span>
      </div>
      <p>{reasons[c.reason]}</p>
      <div className="facts">
        <div>
          Run ID{" "}
          {c.origin === "internal" ? (
            <button onClick={() => show(c.execution_id)}>
              #{short(c.execution_id)} <ChevronRight />
            </button>
          ) : (
            <code>{short(c.execution_id)}</code>
          )}
        </div>
        <div>
          Review trigger<strong>{nice(c.reason)}</strong>
        </div>
        {c.input_chars != null && (
          <div>
            Input size
            <strong>{c.input_chars.toLocaleString()} characters</strong>
          </div>
        )}
        {c.risk != null && (
          <div>
            Estimated risk<strong>{pct(c.risk)}</strong>
          </div>
        )}
        {c.origin === "external" && (
          <small>
            Verify the request with the agent owner. Payloads stay in the
            calling process.
          </small>
        )}
      </div>
      {can && seconds > 0 ? (
        <div className="actions">
          {confirm ? (
            <>
              <button onClick={() => set("")}>Cancel</button>
              <button
                disabled={busy}
                className={confirm === "approved" ? "primary" : "danger"}
                onClick={() => decide(c.id, confirm)}
              >
                Confirm {confirm === "approved" ? "approval" : "denial"}
              </button>
            </>
          ) : (
            <>
              <button onClick={() => set("denied")}>
                <X />
                Deny
              </button>
              <button onClick={() => set("approved")} className="primary">
                <Check />
                Approve
              </button>
            </>
          )}
        </div>
      ) : (
        <small>{seconds === 0 ? "Review expired" : "Read only"}</small>
      )}
    </div>
  );
}
function Executions({ runs, show, queue, go, brief }) {
  const [query, filter] = useState(""),
    [status, select] = useState("");
  const state = (r) =>
    queue.some((c) => c.execution_id === r.execution_id) ? "waiting" : r.status;
  const visible = runs.filter(
    (r) =>
      (!status || state(r) === status) &&
      [r.execution_id, op(r), labels[worker(r)], state(r)]
        .join(" ")
        .toLowerCase()
        .includes(query.toLowerCase()),
  );
  return (
    <section className="table">
      <div className="title">
        <h2>{brief ? "Recent executions" : "All executions"}</h2>
        {brief ? (
          <button onClick={() => go(2)}>
            View all <ArrowRight />
          </button>
        ) : (
          <div className="row">
            <input
              aria-label="Search"
              type="search"
              placeholder="Find run or operation"
              value={query}
              onChange={(e) => filter(e.target.value)}
            />
            <select
              aria-label="Status"
              onChange={(e) => select(e.target.value)}
            >
              <option value="">All states</option>
              {["running", "completed", "waiting", "failed"].map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
          </div>
        )}
      </div>
      <div className="scroll">
        <table>
          <thead>
            <tr>
              {[
                "Run ID",
                "Agent",
                "Latest tool",
                "Status",
                "Steps",
                "Duration",
                "Started",
                "",
              ].map((name) => (
                <th key={name}>{name}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {visible.slice(0, brief ? 6 : 100).map((r) => {
              const who = worker(r) || "supervisor",
                Icon = roles[who];
              return (
                <tr key={r.execution_id} onClick={() => show(r.execution_id)}>
                  <td>
                    <button>
                      <code>#{short(r.execution_id)}</code>
                    </button>
                  </td>
                  <td>
                    <div className={"row " + who}>
                      <Icon />
                      {labels[who]}
                    </div>
                  </td>
                  <td>
                    <code>{op(r) || "—"}</code>
                  </td>
                  <td>
                    <Badge state={state(r)} />
                  </td>
                  <td>{r.trace.length}</td>
                  <td>{duration(r.elapsed_ms)}</td>
                  <td title={new Date(r.started_at).toLocaleString()}>
                    {time(r.started_at)}
                  </td>
                  <td>
                    <ChevronRight />
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {!visible.length && <div className="empty">No matching executions</div>}
    </section>
  );
}

function Drawer({ children, close }) {
  const ref = useRef(null);
  useEffect(() => {
    ref.current.showModal();
  }, []);
  return (
    <dialog
      ref={ref}
      onCancel={close}
      onClick={(e) => {
        if (e.target === ref.current) close();
      }}
    >
      <article>
        <button className="close" title="Close" onClick={close}>
          <X />
        </button>
        {children}
      </article>
    </dialog>
  );
}
function Inspect({ run, result, checks, review }) {
  return (
    <>
      <div className="eyebrow">EXECUTION TRACE</div>
      <h1>Run #{short(run.execution_id)}</h1>
      <div className="row">
        <Badge state={run.status} />
        <small>
          {new Date(run.started_at).toLocaleString()} ·{" "}
          {duration(run.elapsed_ms)}
        </small>
      </div>
      {checks.map((c) =>
        c.state === "pending" ? (
          review(c)
        ) : (
          <div key={c.id} className="line">
            <strong>{c.operation}</strong>
            <span>{nice(c.reason)}</span>
            <Badge state={c.state} />
          </div>
        ),
      )}
      <h2>Agent timeline</h2>
      {run.trace.map((s) => (
        <div key={s.step} className="event">
          <b>{s.step}</b>
          <div>
            <div className="row">
              <strong>{labels[s.agent] || s.agent}</strong>
              <Badge state={s.status} />
            </div>
            <p>
              {[
                s.tool,
                s.check && nice(s.check) + " check",
                s.input_chars != null && s.input_chars + " characters",
                s.review_ms != null && duration(s.review_ms) + " in review",
                s.model,
                s.prompt_tokens != null && s.prompt_tokens + " input tokens",
                s.completion_tokens != null &&
                  s.completion_tokens + " output tokens",
              ]
                .filter(Boolean)
                .join(" · ")}
            </p>
            {s.risk != null && (
              <details>
                <summary>
                  Risk {pct(s.risk)} · Show log-odds contributions
                </summary>
                <pre>{JSON.stringify(s.log_odds_terms, null, 2)}</pre>
              </details>
            )}
          </div>
          <small>{duration(s.duration_ms)}</small>
        </div>
      ))}
      {result && (
        <>
          <h2>Checked output</h2>
          <pre>{JSON.stringify(result, null, 2)}</pre>
        </>
      )}
      <a
        className="export"
        download={run.execution_id + ".json"}
        href={
          "data:application/json;charset=utf-8," +
          encodeURIComponent(JSON.stringify({ run, checks }, null, 2))
        }
      >
        <Download />
        Export trace metadata
      </a>
    </>
  );
}
function NewRun({ tools, start, data }) {
  const names = Object.keys(tools);
  const [steps, set] = useState([
    names.includes("text_stats") ? "text_stats" : names[0],
  ]);
  function submit(e) {
    e.preventDefault();
    const f = new FormData(e.target);
    start({
      goal: f.get("goal"),
      document: f.get("document"),
      require_review: f.has("review"),
      actions: steps.map((tool, i) => ({
        tool,
        source: i ? "previous" : "input",
        arguments: Object.fromEntries(
          Object.keys(tools[tool].arguments.properties).map((key) => [
            key,
            f.get(i + key),
          ]),
        ),
      })),
    });
  }
  return (
    <>
      <div className="eyebrow">LOCAL LANGGRAPH</div>
      <h1>New supervised run</h1>
      <p>
        Explicit steps run on your input. Each step after the first uses the
        previous output. No cloud calls.
      </p>
      <form onSubmit={submit}>
        <label>
          Goal
          <input
            required
            name="goal"
            maxLength={500}
            placeholder="What should the workflow do?"
          />
        </label>
        <label>
          Input document
          <textarea
            required
            name="document"
            rows={5}
            maxLength={12000}
            placeholder="Paste text or JSON"
          />
        </label>
        {steps.map((name, i) => (
          <div key={i} className="step">
            <div className="row">
              <strong>
                Step {i + 1} · {labels[tools[name].role]}
              </strong>
              {i > 0 && (
                <button
                  type="button"
                  onClick={() => set(steps.filter((_, j) => j !== i))}
                >
                  Remove
                </button>
              )}
            </div>
            <select
              aria-label={"Operation " + (i + 1)}
              value={name}
              onChange={(e) =>
                set(steps.map((s, j) => (i === j ? e.target.value : s)))
              }
            >
              {names.map((n) => (
                <option key={n}>{n}</option>
              ))}
            </select>
            <small>
              {tools[name].description}
              {data.protected.includes(name) ? " · Mandatory approval" : ""}
            </small>
            {Object.keys(tools[name].arguments.properties).map((key) => (
              <label key={key}>
                {key}
                <input name={i + key} required maxLength={120} />
              </label>
            ))}
          </div>
        ))}
        {steps.length < 3 && (
          <button type="button" onClick={() => set([...steps, "text_stats"])}>
            <Plus />
            Add step
          </button>
        )}
        <label className="row">
          <input type="checkbox" name="review" defaultChecked />
          Require approval before each tool call
        </label>
        <button className="primary">
          Start run <ArrowRight />
        </button>
      </form>
    </>
  );
}
function Connect({ data }) {
  return (
    <>
      <div className="eyebrow">PYTHON CLIENT</div>
      <h1>Connect an agent</h1>
      <p>
        Wrap a trusted Python tool on the same host. Only the operation name,
        run ID and a binding digest go to the server. The agent waits for an
        operator.
      </p>
      <h2>1. Configure an operation</h2>
      <p>
        Set MESH_EXTERNAL_REVIEW in private/local.env to a comma-separated list
        of permitted operation names. Restart with bash scripts/local.sh up.
      </p>
      <pre>Allowed now · {data.external.join(", ") || "None"}</pre>
      <h2>2. Separate the credentials</h2>
      <p>
        Provide only MESH_AGENT_TOKEN to the agent process. Keep operator
        credentials out of the runtime.
      </p>
      <h2>3. Wrap the tool boundary</h2>
      <pre>
        {
          "from aegis_mesh.client import supervised_call\n\nresult = supervised_call(\n    operation_name, trusted_function, payload\n)"
        }
      </pre>
      <p>
        The function receives one JSON-compatible value. A denied or expired
        request stops the call. This client only supervises wrapped calls.
        External outcomes are self-reported.
      </p>
    </>
  );
}
createRoot(document.getElementById("root")).render(<App />);

function Research({ report }) {
  const { follow_up: study, first_test_explanation: ex } = report;
  const [view, choose] = useState("policies");
  const names = {
    none: "No verification",
    always: "Always verify",
    ties: "Ties only",
    fixed_margin: "Margin ≤ 0.05",
    adaptive: "Adaptive",
    validation_sigmoid: "Calibrated adaptive",
  };
  const largest = Math.max(...Object.values(ex.contributions).map(Math.abs));
  return (
    <>
      <section className="pad">
        <div className="row">
          <FlaskConical />
          <h2>{report.scope}</h2>
        </div>
        <p>
          {study.test_n} tasks across {report.split.test.groups} groups. This
          exploratory follow-up reuses an inspected test split. Checks count
          second selections. No cloud cost or elapsed time was measured.
        </p>
        <label>
          Compare
          <select value={view} onChange={(e) => choose(e.target.value)}>
            <option value="policies">Verification strategies</option>
            <option value="ablations">Removed features</option>
          </select>
        </label>
        <div className="scroll">
          <table>
            <thead>
              <tr>
                {[
                  view === "policies" ? "Strategy" : "Removed",
                  "Correct",
                  "Checks",
                  "Missed errors",
                  "Fixed",
                  "Introduced",
                ].map((h) => (
                  <th key={h}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {Object.entries(study[view]).map(([name, value]) => (
                <tr key={name}>
                  <td>{names[name] || nice(name)}</td>
                  <td>{value.correct}</td>
                  <td>{value.checks}</td>
                  <td>{value.missed_errors}</td>
                  <td>{value.fixed}</td>
                  <td>{value.introduced}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p>
          Random checking at the same budget of {study.uniform_random.checks}{" "}
          checks averaged {study.uniform_random.mean_correct} correct over{" "}
          {study.uniform_random.repeats} draws. The tie rule matched adaptive
          accuracy with fewer checks.
        </p>
      </section>
      <div className="split" style={{ marginTop: 18 }}>
        <section className="pad">
          <h2>SHAP contributions</h2>
          <p>
            First test prediction · {report.selected}. The baseline error
            probability was {(ex.baseline * 100).toFixed(2)}%. The model
            assigned {(ex.probability * 100).toFixed(2)}% after observing the
            features.
          </p>
          {Object.entries(ex.contributions)
            .sort((a, b) => Math.abs(b[1]) - Math.abs(a[1]))
            .map(([k, v]) => (
              <div key={k} className="line">
                <code>{nice(k)}</code>
                <span
                  style={{
                    width: "35%",
                    background: "#f2f4fa",
                    borderRadius: 4,
                    marginLeft: "auto",
                  }}
                >
                  <span
                    style={{
                      display: "block",
                      background: v > 0 ? "#d77727" : "#008879",
                      width: (Math.abs(v) * 100) / largest + "%",
                      height: 9,
                      borderRadius: 4,
                    }}
                  />
                </span>
                <strong>
                  {v > 0 ? "+" : ""}
                  {(100 * v).toFixed(2)} pp
                </strong>
              </div>
            ))}
          <small>
            Signed changes in percentage points. These explain a benchmark
            prediction only.
          </small>
        </section>
        <section className="pad">
          <h2>Calibration</h2>
          <p>Lower scores are better for both measures.</p>
          {Object.entries(study.reliability).map(([k, m]) => (
            <div key={k}>
              <strong>{nice(k)}</strong>
              <div className="line">
                Brier score<b>{m.brier.toFixed(4)}</b>
              </div>
              <div className="line">
                Calibration error<b>{m.ece.toFixed(4)}</b>
              </div>
            </div>
          ))}
          <p>
            Fitting a sigmoid on the validation data worsened both measures
            here. The model stays offline.
          </p>
        </section>
      </div>
    </>
  );
}
