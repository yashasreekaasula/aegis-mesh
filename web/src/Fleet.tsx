import React, { useEffect, useRef, useState } from "react";
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  BarChart3,
  Bot,
  Check,
  ChevronRight,
  Clock3,
  Code2,
  Download,
  FlaskConical,
  GitBranch,
  Grid2X2,
  History,
  Inbox,
  KeyRound,
  Layers3,
  LogOut,
  Menu,
  Moon,
  Network,
  Pause,
  Play,
  Plus,
  RefreshCw,
  ShieldCheck,
  SlidersHorizontal,
  Sun,
  Users,
  X,
} from "lucide-react";
import {
  ReactFlow,
  Controls,
  Background,
  Position,
  MarkerType,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import "./fleet.css";

type Contract = { kind: string; version: number; tolerance: number };
type Rule = {
  contract?: Contract | null;
  access: string;
  reviewers: number;
  verification: string;
  sensitivity: number;
  mode: string | null;
};
type Policy = {
  mode: string;
  review_at: number;
  hourly_calls: number;
  operations: Record<string, Rule>;
};
type Agent = {
  id: string;
  name: string;
  online: boolean;
  suspended: boolean;
  last_seen: string | null;
  framework: string;
  revision: number;
  version: string | null;
  rules: Policy;
};
type Decision = {
  contract?: Contract | null;
  effect: string;
  required: number;
  score: number;
  points: Record<string, number>;
  reasons: string[];
  verification: string;
};
type Span = {
  id: string;
  agent: string;
  operation: string;
  trace: string;
  parent: string | null;
  state: string;
  mode: string;
  version: string;
  revision: number;
  verification: string | null;
  evidence: string | null;
  started_at: string;
  expires_at: string;
  decision: Decision;
  votes: { actor: string; decision: string; reason: string; at: string }[];
  outcome: {
    success: boolean;
    milliseconds: number;
    tokens: number | null;
    cost_micros: number | null;
  } | null;
};
type Key = {
  id: string;
  label: string;
  role: string;
  agent: string | null;
  revoked: boolean;
};
type Result = { token: string; agent: string; role: string; org: string };
type Data = {
  workspace: { org: string; name: string };
  role: string;
  actor: string;
  local: boolean;
  agents: Agent[];
  spans: Span[];
  keys: Key[];
  events: {
    seq: number;
    at: string;
    actor: string;
    subject: string;
    action: string;
  }[];
};
type Props = {
  token: string;
  initial: Data;
  leave: () => void;
  mark: React.ReactNode;
  lab: (back: () => void) => Promise<React.ReactNode>;
};
type Change = (path: string, payload: unknown) => Promise<void>;
const nice = (s: string) => s.replaceAll("_", " ");
const short = (s: string) => s?.slice(0, 8);
const stamp = (s: string | null) =>
  s
    ? new Date(s).toLocaleString(undefined, {
        month: "short",
        day: "numeric",
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
      })
    : "No heartbeat";
const status = (a: Agent) =>
  a.suspended
    ? "suspended"
    : a.online
      ? "online"
      : a.last_seen
        ? "offline"
        : "unconnected";
const isAlert = (r: Span) =>
  r.decision.effect !== "allow" ||
  ["denied", "expired", "failed", "cancelled"].includes(r.state) ||
  ["FAILED", "VERIFIER_UNAVAILABLE", "REQUIRES_HUMAN_REVIEW"].includes(
    r.verification || "",
  );
function Tag({ value }: { value: string }) {
  const tone = ["succeeded", "online", "passed", "allow"].includes(
    value.toLowerCase(),
  )
    ? "green"
    : ["pending", "review", "expired", "REQUIRES_HUMAN_REVIEW"].includes(value)
      ? "orange"
      : [
            "denied",
            "deny",
            "failed",
            "FAILED",
            "suspended",
            "VERIFIER_UNAVAILABLE",
          ].includes(value)
        ? "red"
        : ["running", "authorized", "observing"].includes(value)
          ? "blue"
          : "muted";
  return (
    <span className={"badge " + tone}>
      <i />
      {nice(value.toLowerCase())}
    </span>
  );
}
async function call<T>(
  token: string,
  path: string,
  payload?: unknown,
): Promise<T> {
  const res = await fetch("/api/v2/" + path, {
    method: payload === undefined ? "GET" : "POST",
    headers: {
      Authorization: "Bearer " + token,
      "Content-Type": "application/json",
    },
    body: payload === undefined ? undefined : JSON.stringify(payload),
    redirect: "error",
    cache: "no-store",
  });
  if (!res.ok) {
    const info = await res.json().catch(() => ({}));
    throw Error(
      (
        {
          401: "Check your workspace credential.",
          403: "This credential cannot perform that action.",
          422: "Check the names, limits and policy settings.",
          429: "Rate limited. Wait a minute before retrying.",
          503: "The control plane is unavailable.",
        } as Record<number, string>
      )[res.status] || nice(info.detail || "Request failed"),
    );
  }
  return res.json();
}
export function loadFleet(token: string) {
  return call<Data>(token, "fleet");
}
function useLive(token: string, onData: (d: Data) => void, leave: () => void) {
  const [live, setLive] = useState(false);
  useEffect(() => {
    let active = true;
    const controller = new AbortController();
    async function watch() {
      while (active) {
        try {
          const res = await fetch("/api/v2/stream", {
            headers: { Authorization: "Bearer " + token },
            redirect: "error",
            cache: "no-store",
            signal: controller.signal,
          });
          if ([401, 403].includes(res.status)) {
            leave();
            return;
          }
          if (!res.ok || !res.body) throw Error();
          const reader = res.body
            .pipeThrough(new TextDecoderStream())
            .getReader();
          let pending = "";
          while (active) {
            const { value, done } = await reader.read();
            if (done) break;
            pending += value;
            const parts = pending.split("\n\n");
            pending = parts.pop() || "";
            for (const part of parts) {
              if (part.startsWith("event: unavailable")) throw Error();
              if (part.startsWith("data: ")) onData(JSON.parse(part.slice(6)));
              setLive(true);
            }
          }
        } catch {
          if (!active) return;
          setLive(false);
          await new Promise((resolve) => setTimeout(resolve, 4000));
        }
      }
    }
    watch();
    return () => {
      active = false;
      controller.abort();
    };
  }, [token]);
  return live;
}
const nav = [
  ["Overview", Grid2X2],
  ["Connected agents", Bot],
  ["Live supervision", Activity],
  ["Dependencies", GitBranch],
  ["Approvals", Inbox],
  ["Policies", SlidersHorizontal],
  ["Verification", ShieldCheck],
  ["Analytics", BarChart3],
  ["Alerts", AlertTriangle],
  ["Access", KeyRound],
  ["Audit log", History],
  ["Integration guide", Code2],
] as const;

function Graph({
  agents,
  runs,
  select,
}: {
  agents: Agent[];
  runs: Span[];
  select: (a: Agent) => void;
}) {
  const links = new Map<
    string,
    { source: string; target: string; count: number }
  >();
  for (const r of runs) {
    const parent = runs.find((x) => x.id === r.parent);
    if (parent && parent.agent !== r.agent) {
      const k = parent.agent + r.agent;
      links.set(k, {
        source: parent.agent,
        target: r.agent,
        count: (links.get(k)?.count || 0) + 1,
      });
    }
  }
  const [compact, resize] = useState(window.innerWidth < 630);
  useEffect(() => {
    const onResize = () => resize(window.innerWidth < 630);
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);
  const roots = new Set(Array.from(links.values(), (l) => l.source));
  links.forEach((l) => roots.delete(l.target));
  const sorted = [...agents].sort(
    (a, b) => Number(roots.has(b.id)) - Number(roots.has(a.id)),
  );
  const nodes = sorted.map((a, i) => ({
    id: a.id,
    position: compact
      ? { x: 0, y: 145 * i }
      : { x: (i % 3) * 265, y: Math.floor(i / 3) * 150 },
    sourcePosition: compact ? Position.Bottom : Position.Right,
    targetPosition: compact ? Position.Top : Position.Left,
    data: {
      label: (
        <div>
          <strong>
            <Bot />
            {a.name}
          </strong>
          <small>
            {a.framework} · {status(a)}
          </small>
        </div>
      ),
    },
  }));
  const edges = Array.from(links.entries()).map(([id, l]) => ({
    ...l,
    id,
    label: String(l.count),
    type: "smoothstep",
    labelStyle: { fill: "#142f3b" },
    style: { stroke: "#00a18b", strokeWidth: 2 },
    markerEnd: { type: MarkerType.ArrowClosed, color: "#00a18b" },
  }));
  return (
    <div className="net">
      <ReactFlow
        key={String(compact) + sorted.map((a) => a.id).join()}
        nodes={nodes}
        edges={edges}
        fitView
        fitViewOptions={{ maxZoom: 1.2, padding: 0.18 }}
        minZoom={0.15}
        nodesConnectable={false}
        nodesDraggable={false}
        onNodeClick={(_, node) => select(agents.find((a) => a.id === node.id)!)}
      >
        <Background color="#acbbcc" gap={17} size={1} />
        <Controls showInteractive={false} />
      </ReactFlow>
    </div>
  );
}
function SidePanel({
  close,
  children,
}: {
  close: () => void;
  children: React.ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    ref.current?.showModal();
  }, []);
  return (
    <dialog ref={ref} onCancel={close}>
      <article>
        <button title="Close" className="close" onClick={close}>
          <X />
        </button>
        {children}
      </article>
    </dialog>
  );
}
function Guide({ agent }: { agent?: Agent }) {
  const op = agent && Object.keys(agent.rules.operations)[0];
  return (
    <div className="guide min-w-0">
      <h2>Install from the repository</h2>
      <pre>python -m pip install ./sdk</pre>
      <h2>Set the agent environment</h2>
      <p>
        Store the issued key as AEGIS_AGENT_TOKEN in your runtime’s secret
        manager. Keep administrative credentials separate.
      </p>
      <pre>
        {"AEGIS_URL=http://127.0.0.1:8000\nAEGIS_MODE=" +
          (agent?.rules.mode || "observe") +
          "\nAEGIS_VERSION=1"}
      </pre>
      <p>
        For another host, use a private HTTPS origin. Passive mode never blocks
        the caller. Enable supervised mode on the client and server before
        relying on checks.
      </p>
      <h2>Attach an existing function</h2>
      <pre>
        {"from aegis_mesh_sdk import AegisClient\n\nwith AegisClient.from_env() as client:\n    " +
          (agent?.rules.mode === "enforce"
            ? "result = client.execute(\n        " +
              JSON.stringify(op) +
              ", document\n    )"
            : "run = client.supervise(\n        operation=" +
              (op ? JSON.stringify(op) : "operation_name") +
              "\n    )(existing_function)\n    result = run(task)")}
      </pre>
      <p>
        Keep the client open for the service lifetime. A heartbeat arrives every
        30 seconds. The agent appears offline after 90 seconds of silence.
      </p>
      <p>
        Wrap a Python function, an async LangGraph node or a shared dispatch
        function. The gateway only supports the server’s bounded registry. Read
        sdk/README.md for input limits and verification details.
      </p>
    </div>
  );
}
const modes = ["observe", "supervise", "enforce"];
const blank = (): Rule => ({
  access: "review",
  sensitivity: 0,
  reviewers: 1,
  verification: "none",
  mode: null,
});
function PolicyForm({
  agent,
  token,
  save,
  busy,
}: {
  agent?: Agent;
  token: string;
  save: Change;
  busy: boolean;
}) {
  const [policy, update] = useState<Policy>(
    agent?.rules || {
      mode: "observe",
      review_at: 60,
      hourly_calls: 1000,
      operations: {},
    },
  );
  const [lines, edit] = useState<[string, Rule][]>(
    agent ? Object.entries(agent.rules.operations) : [["", blank()]],
  );
  const [preview, setPreview] = useState(""),
    [versions, history] = useState<{ revision: number; rules: Policy }[]>([]),
    [json, setJson] = useState("");
  const compose = () => ({ ...policy, operations: Object.fromEntries(lines) });
  function patch(i: number, k: string, rule: Rule) {
    edit(lines.map((r, j) => (i === j ? [k, rule] : r)));
    setPreview("");
  }
  function restore(p: Policy) {
    if (
      !modes.includes(p.mode) ||
      !p.operations ||
      !Object.keys(p.operations).length ||
      !Object.values(p.operations).every(
        (r) => r && typeof r.access === "string",
      )
    )
      throw Error();
    edit(
      Object.entries(p.operations).map(([k, r]) => [k, { ...blank(), ...r }]),
    );
    update(p);
    setPreview("");
  }
  const path = "agents/" + agent?.id;
  async function simulate() {
    try {
      const res = await call<Decision>(token, path + "/simulate", {
        operation: lines[0][0],
        policy: compose(),
      });
      setPreview(
        nice(
          res.effect +
            " · " +
            res.score +
            " points · " +
            (res.reasons.join(", ") || "within limits"),
        ),
      );
    } catch (e) {
      setPreview(String(e));
    }
  }
  return (
    <>
      <h1>{agent ? "Edit policy" : "Connect an agent"}</h1>
      <p>
        {agent
          ? agent.name + " · revision " + agent.revision
          : "Issue a scoped key for one existing runtime."}
      </p>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          const f = new FormData(e.currentTarget);
          if (new Set(lines.map(([n]) => n)).size !== lines.length) {
            setPreview("Each operation needs a unique name.");
            return;
          }
          save(
            agent ? path + "/policy" : "agents",
            agent
              ? { policy: compose(), expected_revision: agent.revision }
              : {
                  name: f.get("name"),
                  framework: f.get("framework"),
                  policy: compose(),
                },
          );
        }}
      >
        {!agent && (
          <>
            <label>
              Agent name
              <input
                name="name"
                required
                pattern="[a-zA-Z][a-zA-Z0-9_.\-]{0,62}"
                maxLength={63}
              />
            </label>
            <label>
              Integration
              <select name="framework">
                {[
                  "Python",
                  "LangGraph",
                  "LangChain",
                  "CrewAI",
                  "AutoGen",
                  "REST",
                  "MCP",
                  "Other",
                ].map((v) => (
                  <option key={v}>{v}</option>
                ))}
              </select>
            </label>
            <small>
              Integration labels describe your runtime. Use the Python wrapper
              or the REST API to send events.
            </small>
          </>
        )}
        <label>
          Supervision mode
          <select
            value={policy.mode}
            onChange={(e) => {
              update({ ...policy, mode: e.target.value });
              if (e.target.value === "enforce")
                edit(
                  lines.map(([k, v]) => [
                    k,
                    {
                      ...v,
                      contract: null,
                      verification: "independent",
                      mode: null,
                    },
                  ]),
                );
              setPreview("");
            }}
          >
            {modes.map((m) => (
              <option key={m}>{m}</option>
            ))}
          </select>
        </label>
        <small>
          {policy.mode === "observe"
            ? "Record what policy would do. The passive client continues during outages."
            : policy.mode === "supervise"
              ? "A cooperative client must obtain permission before running."
              : "The gateway owns execution. Use registered built-in tool names only. Human post-checks are unavailable."}
        </small>
        <div className="row">
          <label>
            Review at (points)
            <input
              type="number"
              min={1}
              max={100}
              value={policy.review_at}
              onChange={(e) => {
                update({ ...policy, review_at: +e.target.value });
                setPreview("");
              }}
            />
          </label>
          <label>
            Calls per hour
            <input
              type="number"
              min={1}
              max={100000}
              value={policy.hourly_calls}
              onChange={(e) => {
                update({ ...policy, hourly_calls: +e.target.value });
                setPreview("");
              }}
            />
          </label>
        </div>
        {lines.map(([op, r], i) => (
          <div className="step" key={i}>
            <div className="row">
              <strong>Operation {i + 1}</strong>
              {lines.length > 1 && (
                <button
                  type="button"
                  onClick={() => {
                    edit(lines.filter((_, j) => i !== j));
                    setPreview("");
                  }}
                >
                  Remove
                </button>
              )}
            </div>
            <label>
              Operation name
              <input
                required
                maxLength={63}
                pattern="[a-zA-Z][a-zA-Z0-9_.\-]{0,62}"
                value={op}
                onChange={(e) => patch(i, e.target.value, r)}
              />
            </label>
            <div className="row">
              <label>
                Access
                <select
                  value={r.access}
                  onChange={(e) =>
                    patch(i, op, { ...r, access: e.target.value })
                  }
                >
                  {["allow", "review", "deny"].map((a) => (
                    <option key={a}>{a}</option>
                  ))}
                </select>
              </label>
              <label>
                Sensitivity (0–70)
                <input
                  type="number"
                  min={0}
                  max={70}
                  value={r.sensitivity}
                  onChange={(e) =>
                    patch(i, op, { ...r, sensitivity: +e.target.value })
                  }
                />
              </label>
            </div>
            <div className="row">
              <label>
                Reviewers
                <select
                  value={r.reviewers}
                  onChange={(e) =>
                    patch(i, op, { ...r, reviewers: +e.target.value })
                  }
                >
                  <option>1</option>
                  <option>2</option>
                </select>
              </label>
              <label>
                Verification
                <select
                  value={r.verification}
                  onChange={(e) =>
                    patch(i, op, {
                      ...r,
                      verification: e.target.value,
                      contract: null,
                    })
                  }
                >
                  {["none", "human", "independent"].map((x) => (
                    <option key={x}>{x}</option>
                  ))}
                </select>
              </label>
            </div>
            {r.verification === "independent" &&
              (r.mode || policy.mode) !== "enforce" && (
                <>
                  <label>
                    Reference check
                    <select
                      value={r.contract?.kind || ""}
                      onChange={(e) =>
                        patch(i, op, {
                          ...r,
                          contract: e.target.value
                            ? { kind: e.target.value, version: 1, tolerance: 0 }
                            : null,
                        })
                      }
                    >
                      <option value="">External attestation</option>
                      <option value="exact">Exact JSON match</option>
                      <option value="absolute">
                        Absolute numeric tolerance
                      </option>
                      <option value="grounding">
                        Literal excerpt in source
                      </option>
                    </select>
                  </label>
                  {r.contract?.kind === "absolute" && (
                    <label>
                      Absolute tolerance
                      <input
                        type="number"
                        min="0"
                        max="1000000000000"
                        step="any"
                        value={r.contract.tolerance}
                        onChange={(e) =>
                          patch(i, op, {
                            ...r,
                            contract: {
                              kind: "absolute",
                              version: 1,
                              tolerance: +e.target.value,
                            },
                          })
                        }
                      />
                    </label>
                  )}
                  <small>
                    Use a separate verifier credential. Values stay on the
                    client. A literal match only checks whether text appears in
                    a source.
                  </small>
                </>
              )}
            {r.mode && <small>Mode override · {r.mode}</small>}
          </div>
        ))}
        <button type="button" onClick={() => edit([...lines, ["", blank()]])}>
          <Plus />
          Add operation
        </button>
        {agent && (
          <div className="row">
            <button type="button" onClick={simulate}>
              Preview first rule
            </button>
            <button
              type="button"
              onClick={() =>
                call<typeof versions>(token, path + "/policies")
                  .then(history)
                  .catch((e) => setPreview(e.message))
              }
            >
              Version history
            </button>
          </div>
        )}
        {versions.length > 0 && (
          <label>
            Load revision
            <select
              defaultValue=""
              onChange={(e) => restore(versions[+e.target.value].rules)}
            >
              <option value="" disabled>
                Choose revision
              </option>
              {versions.map((v, i) => (
                <option value={i} key={i}>
                  Revision {v.revision}
                </option>
              ))}
            </select>
          </label>
        )}
        <details>
          <summary>Policy JSON</summary>
          <pre>{JSON.stringify(compose(), null, 2)}</pre>
          <textarea
            rows={5}
            placeholder="Paste a policy document"
            value={json}
            onChange={(e) => setJson(e.target.value)}
          />
          <button
            type="button"
            onClick={() => {
              try {
                restore(JSON.parse(json));
              } catch {
                setPreview("Invalid policy document");
              }
            }}
          >
            Load JSON into form
          </button>
        </details>
        {preview && <p role="status">{preview}</p>}
        {agent && (
          <small>
            Saving creates a revision and cancels unused authorizations and
            pending approvals.
          </small>
        )}
        <button className="primary" disabled={busy}>
          {agent ? "Save revision" : "Generate agent key"}
        </button>
      </form>
    </>
  );
}
const time = (s: string) => new Date(s).toLocaleTimeString("en-GB");
export default function Fleet({ token, initial, leave, mark, lab }: Props) {
  const [data, set] = useState(initial),
    [page, navTo] = useState(0),
    [drawer, show] = useState(""),
    [menu, expand] = useState(false),
    [secret, issue] = useState<Result | null>(null),
    [error, warn] = useState(""),
    [busy, lock] = useState(false),
    [labView, launch] = useState<React.ReactNode>(null);
  const [dark, theme] = useState(
      localStorage.getItem("mesh-theme") === "night",
    ),
    [filter, search] = useState(""),
    [range, period] = useState(0);
  const live = useLive(token, set, leave);
  const { spans, agents, actor, role, workspace } = data;
  const admin = role === "admin",
    reviewer = admin || role === "reviewer";
  const [now, tick] = useState(Date.now());
  useEffect(() => {
    const id = setInterval(() => tick(Date.now()), 1000);
    return () => clearInterval(id);
  }, []);
  const close = () => {
    issue(null);
    show("");
    warn("");
  };
  const go = (n: number) => {
    navTo(n);
    search("");
    period(0);
    expand(false);
    close();
    window.scrollTo(0, 0);
  };
  const refresh = async () => {
    try {
      set(await loadFleet(token));
    } catch (e) {
      warn(String(e));
    }
  };
  const change: Change = async (path, payload) => {
    if (busy) return;
    lock(true);
    warn("");
    try {
      const resp = await call<Result>(token, path, payload);
      if (resp.token) {
        issue(resp);
        show("secret");
      } else close();
      await refresh();
    } catch (e) {
      warn(String(e));
    } finally {
      lock(false);
    }
  };
  const byId = (id: string) => agents.find((a) => a.id === id);
  const name = (id: string) => byId(id)?.name || short(id);
  const selected = byId(drawer.split("/")[1]),
    current = spans.find((x) => x.id === drawer);
  const key = data.keys.find((k) => k.id === drawer.split("/")[1]);
  const queue = spans.filter((r) => r.state === "pending");
  const alerts = spans.filter(isAlert);
  const matches = (...s: string[]) =>
    s.join(" ").toLowerCase().includes(filter.toLowerCase());
  const shown = spans.filter(
    (s) =>
      (!range || Date.parse(s.started_at) > now - range * 3600000) &&
      matches(
        name(s.agent),
        s.id,
        s.trace,
        s.operation,
        s.state,
        s.verification || "",
      ),
  );
  const totals = (field: "cost_micros" | "tokens") =>
    shown.flatMap((r) =>
      r.outcome?.[field] == null ? [] : [r.outcome[field]],
    );
  const sum = (v: number[]) => v.reduce((a, b) => a + b, 0);
  const counts = [
    {
      title: "Online agents",
      value: agents.filter((a) => a.online && !a.suspended).length,
      sub: agents.length + " registered",
      Icon: Bot,
      tone: "blue",
      pg: 1,
    },
    {
      title: "Operations",
      value: spans.length,
      sub: "Latest 200 records",
      Icon: Activity,
      tone: "purple",
      pg: 2,
    },
    {
      title: "Awaiting review",
      value: queue.length,
      sub:
        queue.filter((r) => r.votes.length > 0).length + " partially approved",
      Icon: Clock3,
      tone: "orange",
      pg: 4,
    },
    {
      title: "Verified results",
      value: spans.filter((r) => r.verification === "PASSED").length,
      sub:
        spans.filter((r) => r.verification === "FAILED").length +
        " failed verification",
      Icon: ShieldCheck,
      tone: "green",
      pg: 6,
    },
  ];
  function events(list: Span[], title: string, limited = false) {
    return (
      <section className="table">
        <div className="title">
          <h2>{title}</h2>
          {limited ? (
            <button onClick={() => go(2)}>
              View history <ArrowRight />
            </button>
          ) : (
            <button
              onClick={() => {
                const a = document.createElement("a");
                a.href = URL.createObjectURL(
                  new Blob([JSON.stringify(list, null, 2)], {
                    type: "application/json",
                  }),
                );
                a.download = "agent-activity.json";
                a.click();
                setTimeout(() => URL.revokeObjectURL(a.href), 1000);
              }}
            >
              <Download />
              Export
            </button>
          )}
        </div>
        {list.length ? (
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  {[
                    "Agent",
                    "Operation",
                    "State",
                    "Risk points",
                    "Verification",
                    "Latency",
                    "Started",
                    "",
                  ].map((s) => (
                    <th key={s}>{s}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {list.map((r) => (
                  <tr key={r.id} onClick={() => show(r.id)}>
                    <td>
                      <button>{name(r.agent)}</button>
                    </td>
                    <td>
                      <code>{r.operation}</code>
                    </td>
                    <td>
                      <Tag value={r.state} />
                    </td>
                    <td>{r.decision.score} / 100</td>
                    <td>
                      {r.verification ? <Tag value={r.verification} /> : "—"}
                    </td>
                    <td>
                      {r.outcome
                        ? Math.round(r.outcome.milliseconds) + " ms"
                        : "—"}
                    </td>
                    <td title={stamp(r.started_at)}>{time(r.started_at)}</td>
                    <td>
                      <ChevronRight />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="empty">
            <Activity />
            No matching activity
          </div>
        )}
      </section>
    );
  }
  const searchBar = (
    <div className="bar row">
      <input
        aria-label="Search"
        type="search"
        placeholder="Filter by name, status or trace"
        value={filter}
        onChange={(e) => search(e.target.value)}
      />
      {![1, 5].includes(page) && (
        <select
          aria-label="Time range"
          value={range}
          onChange={(e) => period(+e.target.value)}
        >
          <option value={0}>All recent</option>
          <option value={1}>Last hour</option>
          <option value={24}>Last 24 hours</option>
          <option value={168}>Last 7 days</option>
        </select>
      )}
    </div>
  );
  const map = (
    <section className="map">
      <div className="title">
        <h2>Agent dependencies</h2>
        <button onClick={() => go(3)}>
          <Network />
          Explore
        </button>
      </div>
      {agents.length ? (
        <Graph
          agents={agents}
          runs={spans}
          select={(a) => show("agent/" + a.id)}
        />
      ) : (
        <div className="empty">Register agents to see their connections.</div>
      )}
      <small className="foot">
        Arrows show observed parent and child calls. Select a node for details.
      </small>
    </section>
  );
  const panel = (
    <section className="queue">
      <div className="title">
        <h2>Approval queue</h2>
        <b>{queue.length}</b>
        <button onClick={() => go(4)}>
          View all <ArrowRight />
        </button>
      </div>
      {queue.length ? (
        queue.slice(0, 3).map((r) => (
          <button
            key={r.id}
            className="item text-left"
            onClick={() => show(r.id)}
          >
            <span className="tile orange">
              <Clock3 />
            </span>
            <div>
              <strong>{r.operation}</strong>
              <small>
                {name(r.agent)} · {nice(r.decision.reasons.join(", "))}
              </small>
            </div>
            <ChevronRight />
          </button>
        ))
      ) : (
        <div className="empty">
          <ShieldCheck />
          <h2>All caught up</h2>
          <p>No pending tool decisions.</p>
        </div>
      )}
    </section>
  );
  if (labView) return labView;
  return (
    <div className={"fleet shell" + (dark ? " night" : "")}>
      {menu && <div className="shade" onClick={() => expand(false)} />}
      <aside className={menu ? "open" : ""}>
        {mark}
        {nav.map(([title, Icon], n) => (
          <React.Fragment key={title}>
            {[0, 4, 9].includes(n) && (
              <div className="navlabel">
                {n === 0
                  ? "WORKSPACE"
                  : n === 4
                    ? "GOVERNANCE"
                    : "ADMINISTRATION"}
              </div>
            )}
            {(n !== 9 || admin) && (
              <button
                className={page === n ? "chosen" : ""}
                onClick={() => go(n)}
              >
                <Icon />
                {title}
                {n === 4 && queue.length > 0 && <b>{queue.length}</b>}
              </button>
            )}
          </React.Fragment>
        ))}
        <div className="spacer" />
        {data.local && (
          <button
            onClick={() =>
              lab(() => launch(null))
                .then(launch)
                .catch((e) => warn(e.message))
            }
          >
            <FlaskConical />
            Local lab & research
          </button>
        )}
        <div className="identity">
          <div className="avatar">{role.slice(0, 2).toUpperCase()}</div>
          <div>
            <strong>{role}</strong>
            <small>{workspace.name}</small>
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
          <span className="org">{workspace.name}</span>
          <ChevronRight />
          <strong>{nav[page][0]}</strong>
          <div className="spacer" />
          <span className={live ? "live" : "disconnected"}>
            <i />
            {live ? "Live" : "Connecting"}
          </span>
          <button
            title="Toggle theme"
            onClick={() => {
              theme(!dark);
              localStorage.setItem("mesh-theme", dark ? "day" : "night");
            }}
          >
            {dark ? <Sun /> : <Moon />}
          </button>
          <button title="Refresh" onClick={refresh}>
            <RefreshCw />
          </button>
        </header>
        <main>
          {!drawer && error && (
            <p role="alert" className="error">
              {error}
            </p>
          )}
          <div className="heading">
            <div>
              <h1>{page === 0 ? "Agent supervision" : nav[page][0]}</h1>
              <p>
                {
                  [
                    "Monitor connected agents and review their operations.",
                    "Heartbeat, integration and version by agent.",
                    "Inspect reported activity and follow each trace.",
                    "Connections derived from recorded parent and child calls.",
                    "Review the request with the owner before granting permission.",
                    "Configure operation access, hourly limits and verification.",
                    "Compare agent reports with separately recorded evidence.",
                    "Rule-based risk and reported usage across the current selection.",
                    "Policy warnings, execution failures and unresolved verification.",
                    "Manage credentials for this workspace.",
                    "Latest 100 administrative and execution events.",
                    "Connect an existing agent through Python or REST.",
                  ][page]
                }
              </p>
            </div>
            {admin && (
              <button
                className="primary"
                onClick={() => show(page === 9 ? "member" : "new")}
              >
                <Plus />
                {page === 9 ? "Add member" : "Connect agent"}
              </button>
            )}
          </div>
          {page === 0 && (
            <>
              {agents.length === 0 ? (
                <section className="welcome">
                  <div className="welcomeText relative z-10">
                    <div className="eyebrow uppercase">Get started</div>
                    <h2>Connect your first agent</h2>
                    <p>
                      Keep your runtime where it is. Register a tool boundary,
                      attach the SDK and watch its first call here.
                    </p>
                    <button onClick={() => go(11)}>
                      Read integration guide <ArrowRight />
                    </button>
                  </div>
                  <div className="welcomeArt select-none pointer-events-none">
                    <Network />
                  </div>
                </section>
              ) : null}
              <div className="metrics">
                {counts.map(({ title, value, sub, Icon, tone, pg }) => (
                  <button key={title} onClick={() => go(pg)}>
                    <span className={"tile " + tone}>
                      <Icon />
                    </span>
                    <div>
                      <strong>{title}</strong>
                      <h3>{value}</h3>
                      <small>{sub}</small>
                    </div>
                  </button>
                ))}
              </div>
              {agents.length > 0 && (
                <div className="split">
                  {map}
                  {panel}
                </div>
              )}
              {events(spans.slice(0, 6), "Recent activity", true)}
            </>
          )}
          {[1, 5].includes(page) && (
            <>
              {searchBar}
              <div className="cards">
                {agents
                  .filter((a) => matches(a.name, a.framework, status(a)))
                  .map((a) => (
                    <section className="pad" key={a.id}>
                      <div className="row">
                        <span className="tile blue">
                          <Bot />
                        </span>
                        <h2>{a.name}</h2>
                        <Tag value={status(a)} />
                      </div>
                      <p>
                        {a.framework} · {a.version || "Version unknown"}
                      </p>
                      <div className="facts">
                        <div>
                          Last heartbeat<strong>{stamp(a.last_seen)}</strong>
                        </div>
                        <div>
                          Policy v{a.revision}
                          <strong>{a.rules.mode}</strong>
                        </div>
                        <div>
                          Operations
                          <strong>
                            {Object.keys(a.rules.operations).length}
                          </strong>
                        </div>
                      </div>
                      <button
                        className="details"
                        onClick={() =>
                          show(
                            (page === 5 && admin ? "policy/" : "agent/") + a.id,
                          )
                        }
                      >
                        {page === 5 && admin ? "Edit policy" : "Agent details"}
                        <ChevronRight />
                      </button>
                    </section>
                  ))}
              </div>
              {!agents.length && (
                <section className="empty">
                  <Bot />
                  No registered agents
                </section>
              )}
            </>
          )}
          {page === 3 && map}
          {[2, 4, 6, 7, 8].includes(page) && searchBar}
          {page === 2 && events(shown, "Execution history")}
          {page === 4 && (
            <>
              {events(
                shown.filter((r) => r.state === "pending"),
                "Pending decisions",
              )}
              <div className="gap" />
              {events(
                shown.filter((r) => r.votes.length > 0),
                "Decision history",
              )}
            </>
          )}
          {page === 6 &&
            events(
              shown.filter((r) => r.verification),
              "Verification results",
            )}
          {page === 8 &&
            events(
              shown.filter(isAlert),
              alerts.length + " recent alerts · filtered view",
            )}
          {page === 7 && (
            <>
              <div className="split">
                <section className="pad">
                  <h2>Risk distribution</h2>
                  <p>
                    Heuristic points, not failure probabilities. Select a band
                    to inspect operations.
                  </p>
                  {[0, 20, 40, 60, 80].map((n) => {
                    const v = shown.filter(
                      (r) =>
                        r.decision.score >= n &&
                        r.decision.score < (n === 80 ? 101 : n + 20),
                    ).length;
                    return (
                      <button
                        key={n}
                        className="band"
                        onClick={() => show("band/" + n)}
                      >
                        <code>
                          {n}–{n === 80 ? 100 : n + 19}
                        </code>
                        <span>
                          <b
                            style={{
                              width: (100 * v) / (shown.length || 1) + "%",
                            }}
                          />
                        </span>
                        {v}
                      </button>
                    );
                  })}
                </section>
                <section className="pad">
                  <h2>Reported usage</h2>
                  <p>Totals exclude missing measurements.</p>
                  {(["tokens", "cost_micros"] as const).map((field) => (
                    <div key={field} className="line">
                      <div>
                        {field === "tokens" ? "Tokens" : "Cost in USD"}
                        <small>
                          {totals(field).length} of {shown.length} calls
                        </small>
                      </div>
                      <h2>
                        {totals(field).length
                          ? field === "tokens"
                            ? sum(totals(field)).toLocaleString()
                            : "$" + (sum(totals(field)) / 1e6).toFixed(6)
                          : "Unknown"}
                      </h2>
                    </div>
                  ))}
                </section>
              </div>
              {events(shown, "Measured operations")}
            </>
          )}
          {page === 9 && admin && (
            <>
              <section className="pad">
                <div className="row">
                  <Users />
                  <h2>{workspace.name}</h2>
                </div>
                <p>{workspace.org}</p>
                {actor === "operator" && (
                  <button className="details" onClick={() => show("org")}>
                    Create workspace
                    <Plus />
                  </button>
                )}
              </section>
              <div className="gap" />
              <section>
                {data.keys.map((k) => (
                  <div className="line" key={k.id}>
                    <strong>{k.label}</strong>
                    <span>{k.role}</span>
                    <code>{short(k.id)}</code>
                    {k.revoked ? (
                      "Revoked"
                    ) : k.id === actor ? (
                      "Current"
                    ) : (
                      <button onClick={() => show("key/" + k.id)}>
                        Manage <ChevronRight />
                      </button>
                    )}
                  </div>
                ))}
                {!data.keys.length && (
                  <div className="empty">No scoped keys issued</div>
                )}
              </section>
            </>
          )}
          {page === 10 && (
            <section>
              {data.events.map((e) => (
                <div className="line" key={e.seq}>
                  <small>{stamp(e.at)}</small>
                  <strong>{nice(e.action)}</strong>
                  <code>
                    {short(e.actor)} → {short(e.subject)}
                  </code>
                </div>
              ))}
              {!data.events.length && (
                <div className="empty">No recorded events</div>
              )}
            </section>
          )}
          {page === 11 && (
            <section className="pad">
              <Guide />
              <a
                className="details"
                href="/docs"
                target="_blank"
                rel="noreferrer"
              >
                REST API reference <ArrowRight />
              </a>
            </section>
          )}
        </main>
      </div>
      {drawer && (
        <SidePanel key={drawer} close={close}>
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
          {drawer === "new" && (
            <PolicyForm {...{ token, busy, save: change }} />
          )}
          {drawer.startsWith("policy/") && selected && (
            <PolicyForm {...{ token, busy, agent: selected, save: change }} />
          )}
          {drawer.startsWith("agent/") && selected && (
            <>
              <div className="eyebrow">CONNECTED AGENT</div>
              <h1>{selected.name}</h1>
              <Tag value={status(selected)} />
              <p>
                {selected.framework} · {stamp(selected.last_seen)}
              </p>
              <p>
                Suspension stops new managed grants. A passive runtime may
                continue.
              </p>
              {admin && (
                <div className="actions">
                  <button onClick={() => show("policy/" + selected.id)}>
                    <SlidersHorizontal />
                    Edit policy
                  </button>
                  <button
                    disabled={busy}
                    onClick={() =>
                      change(
                        "agents/" +
                          selected.id +
                          "/" +
                          (selected.suspended ? "resume" : "suspend"),
                        {},
                      )
                    }
                  >
                    {selected.suspended ? <Play /> : <Pause />}
                    {selected.suspended ? "Resume" : "Suspend"}
                  </button>
                </div>
              )}
              <h2>Active rules</h2>
              <pre>{JSON.stringify(selected.rules, null, 2)}</pre>
              <Guide agent={selected} />
            </>
          )}
          {drawer.startsWith("key/") && key && (
            <>
              <h1>{key.label}</h1>
              <p>
                Both actions immediately disable the current key. Update the
                runtime after rotation.
              </p>
              <div className="actions">
                <button
                  disabled={busy}
                  onClick={() => change("keys/" + key.id + "/rotate", {})}
                >
                  Rotate key
                </button>
                <button
                  className="danger"
                  disabled={busy}
                  onClick={() => change("keys/" + key.id + "/revoke", {})}
                >
                  Revoke key
                </button>
              </div>
            </>
          )}
          {["org", "member"].includes(drawer) && (
            <>
              <h1>{drawer === "org" ? "Create workspace" : "Add member"}</h1>
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  change(
                    drawer === "org" ? "organizations" : "members",
                    Object.fromEntries(new FormData(e.currentTarget)),
                  );
                }}
              >
                {drawer === "org" ? (
                  <>
                    <label>
                      Workspace name
                      <input name="name" required maxLength={64} />
                    </label>
                    <label>
                      Administrator
                      <input name="administrator" required maxLength={64} />
                    </label>
                  </>
                ) : (
                  <>
                    <label>
                      Member label
                      <input name="label" required maxLength={64} />
                    </label>
                    <label>
                      Role
                      <select name="role">
                        {["auditor", "reviewer", "verifier", "admin"].map(
                          (k) => (
                            <option key={k}>{k}</option>
                          ),
                        )}
                      </select>
                    </label>
                  </>
                )}
                <button className="primary" disabled={busy}>
                  Issue credential
                </button>
              </form>
            </>
          )}
          {secret && (
            <>
              <div className="eyebrow">ONE-TIME CREDENTIAL</div>
              <h1>{secret.role} key</h1>
              <p>Save this key securely now. It cannot be displayed again.</p>
              <label>
                Access key
                <input
                  readOnly
                  type="password"
                  value={secret.token}
                  onFocus={(e) => e.target.select()}
                />
              </label>
              <div className="actions">
                <button
                  onClick={() =>
                    navigator.clipboard
                      .writeText(secret.token)
                      .then(() => warn("Key copied."))
                      .catch(() => warn("Select the field and copy manually."))
                  }
                >
                  Copy key
                </button>
                <button className="primary" onClick={close}>
                  Done
                </button>
              </div>
              {secret.agent ? (
                <Guide agent={byId(secret.agent)} />
              ) : (
                <p>
                  Sign out and use this credential to enter the workspace.
                  Organization ID {secret.org}.
                </p>
              )}
            </>
          )}
          {drawer.startsWith("band/") && (
            <>
              <h1>Risk band</h1>
              {shown
                .filter((r) => {
                  const n = Number(drawer.slice(5));
                  return (
                    r.decision.score >= n &&
                    r.decision.score < (n === 80 ? 101 : n + 20)
                  );
                })
                .map((r) => (
                  <button
                    className="item text-left"
                    key={r.id}
                    onClick={() => show(r.id)}
                  >
                    {name(r.agent)} · {r.operation} · {r.decision.score}
                    <ChevronRight />
                  </button>
                ))}
            </>
          )}
          {current && (
            <Trace
              {...{
                r: current,
                spans,
                show,
                name,
                now,
                actor,
                reviewer,
                busy,
                change,
              }}
            />
          )}
          {!current && drawer.match(/^[0-9a-f-]{36}$/) && (
            <p>This record is outside the latest 200 operations.</p>
          )}
        </SidePanel>
      )}
    </div>
  );
}
function Trace({
  r,
  spans,
  show,
  name,
  now,
  actor,
  reviewer,
  busy,
  change,
}: {
  r: Span;
  spans: Span[];
  show: (s: string) => void;
  name: (s: string) => string;
  now: number;
  actor: string;
  reviewer: boolean;
  busy: boolean;
  change: Change;
}) {
  const [why, reason] = useState("");
  const left = Math.max(0, Math.ceil((Date.parse(r.expires_at) - now) / 1000));
  return (
    <>
      <div className="eyebrow">OPERATION TRACE</div>
      <h1>{r.operation}</h1>
      <div className="row">
        <Tag value={r.state} />
        <strong>{name(r.agent)}</strong>
      </div>
      <p>
        {stamp(r.started_at)} · {r.mode} · policy v{r.revision}
      </p>
      <pre>{r.id}</pre>
      <h2>Policy decision</h2>
      <div className="row">
        <Tag value={r.decision.effect} />
        <span>{r.decision.score} risk points</span>
      </div>
      <p>{nice(r.decision.reasons.join(", ") || "within limits")}</p>
      {Object.entries(r.decision.points).map(([k, v]) => (
        <div key={k} className="line">
          <span>{nice(k)}</span>
          <strong>+{v}</strong>
        </div>
      ))}
      {r.mode === "observe" && (
        <p>
          Observation only. The decision describes what a supervised caller
          would do.
        </p>
      )}
      {r.votes.map((v) => (
        <div className="line" key={v.actor}>
          {short(v.actor)} · {v.decision} · {v.reason}
          <small>{stamp(v.at)}</small>
        </div>
      ))}
      {r.state === "pending" && (
        <>
          <h2>
            Approval · {r.votes.length} of {r.decision.required}
          </h2>
          <p>
            {left} seconds left. Confirm intent with the requester. Input
            contents are private.
          </p>
          {reviewer && !r.votes.some((v) => v.actor === actor) && (
            <>
              <label>
                Decision reason
                <input
                  value={why}
                  onChange={(e) => reason(e.target.value)}
                  maxLength={96}
                  placeholder="Short non-sensitive justification"
                />
              </label>
              <div className="actions">
                {["reject", "approve"].map((d) => (
                  <button
                    key={d}
                    disabled={busy || !left || why.trim().length < 2}
                    className={d === "approve" ? "primary" : "danger"}
                    onClick={() =>
                      change("runs/" + r.id + "/review", {
                        decision: d,
                        reason: why.trim(),
                      })
                    }
                  >
                    {d === "approve" ? <Check /> : <X />}
                    {d === "approve" ? "Approve once" : "Reject"}
                  </button>
                ))}
              </div>
            </>
          )}
        </>
      )}
      <h2>Outcome verification</h2>
      {r.verification ? <Tag value={r.verification} /> : <p>No outcome yet.</p>}
      <p>
        {r.mode === "enforce"
          ? "Gateway calculation"
          : r.evidence
            ? "Separate verifier supplied an evidence reference."
            : "Runtime reports alone cannot establish correctness."}
      </p>
      {r.decision.contract && (
        <div className="line">
          <span>Reference check</span>
          <strong>
            {r.decision.contract.kind} v{r.decision.contract.version}{" "}
            {r.decision.contract.kind === "absolute"
              ? "± " + r.decision.contract.tolerance
              : ""}
          </strong>
        </div>
      )}
      {r.evidence && <pre>{r.evidence}</pre>}
      {r.outcome && <pre>{JSON.stringify(r.outcome, null, 2)}</pre>}
      <h2>Related operations</h2>
      {spans
        .filter((x) => x.trace === r.trace)
        .sort((a, b) => a.started_at.localeCompare(b.started_at))
        .map((x) => (
          <button
            key={x.id}
            className="item text-left"
            onClick={() => show(x.id)}
          >
            {name(x.agent)} · {x.operation}
            <Tag value={x.state} />
          </button>
        ))}
    </>
  );
}
