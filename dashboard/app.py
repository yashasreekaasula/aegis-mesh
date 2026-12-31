"""Streamlit only uses the HTTP interface. The browser session supplies the operator token."""

import json
import os
from pathlib import Path
import httpx
import streamlit as st

st.set_page_config(page_title="AEGIS-MESH · Supervisor", page_icon="⬡", layout="wide")
ROOT = Path(__file__).resolve().parents[1]
API = os.environ.get("MESH_API_URL", "http://127.0.0.1:8000").rstrip("/")
st.markdown(
    """<style>
.block-container{max-width:1240px;padding-top:2.6rem}
h1,h2,h3{letter-spacing:-.04em}
section[data-testid="stSidebar"]{border-right:1px solid #d7e2e5}
[data-testid="stMetric"]{background:white}
[data-testid="stMetricValue"]{font-variant-numeric:tabular-nums}
</style>""",
    unsafe_allow_html=True,
)
with st.sidebar:
    st.markdown("## ⬡　AEGIS-MESH")
    st.caption("SUPERVISION  /  OPERATOR")
    token = st.text_input(
        "Operator token",
        type="password",
        help="Use your local MESH_OPERATOR_TOKEN. Never paste AWS credentials here.",
    )
    page = st.radio(
        "Workspace", ["Run a task", "Execution history", "Research results"]
    )
    st.divider()
    st.caption("Local tools only · No model charges")
    st.caption(
        "The history view stores metadata. Document contents and tool results stay out of the journal."
    )


def request(path, body=None):
    try:
        with httpx.Client(timeout=12, trust_env=False) as client:
            reply = client.request(
                "GET" if body is None else "POST",
                API + "/api/v1/" + path,
                headers={"Authorization": "Bearer " + token},
                json=body,
            )
        if reply.status_code == 401:
            st.error("Token rejected. Check the operator token for this server.")
        elif reply.status_code >= 400:
            st.error(
                f"HTTP {reply.status_code} · {reply.json().get('detail', 'request failed')}"
            )
        else:
            return reply.json()
    except (ValueError, httpx.HTTPError):
        st.error("Could not reach the API. Check that the backend is running.")
    st.stop()


def research():
    report = json.loads((ROOT / "reports/selection.json").read_text())
    st.title("When is a second check useful?")
    st.caption("BFCL V4  /  FUNCTION NAME ONLY  /  OFFLINE PILOT")
    st.write(
        "A rule that checks ties matched XGBoost with 16 fewer checks on this partition."
    )
    policies = report["policies"]
    n = report["split"]["test"]["n"]
    for col, (key, p) in zip(st.columns(4), policies.items(), strict=True):
        col.metric(
            {
                "none": "No check",
                "fixed": "Always check",
                "rule": "Tie rule",
                "adaptive": "Adaptive",
            }[key],
            f"{p['correct']} / {n}",
            delta=f"{p['checks']} checks",
            delta_color="off",
            delta_arrow="off",
            border=True,
        )
    st.subheader("Validation loss by model")
    st.caption(
        "Lower Brier loss means smaller probability errors. Selection used validation data only."
    )
    st.bar_chart(
        [
            {"model": k, "Brier loss": v["brier"]}
            for k, v in report["validation"].items()
        ],
        x="model",
        y="Brier loss",
        horizontal=True,
        color="#127B79",
    )
    x = report["first_test_explanation"]
    st.subheader("Why this prediction?")
    st.write(
        f"First held-out task · SHAP baseline {x['baseline']:.1%} → predicted selection error {x['probability']:.1%}"
    )
    st.bar_chart(
        [{"feature": k, "impact": v} for k, v in x["contributions"].items()],
        x="feature",
        y="impact",
        horizontal=True,
    )
    st.caption(
        "One task group accounts for 95 of 200 test cases. These results do not measure end-to-end agent success or cloud spend."
    )


def history():
    st.title("Execution history")
    st.caption("POSTGRESQL  /  MOST RECENT 50 RUNS")
    st.button("Refresh", icon=":material/refresh:")
    rows = request("executions")
    if not rows:
        st.info("No recorded runs. Submit a task to collect a trace.")
        return
    traces = [e for row in rows for e in row["trace"]]
    metrics = {
        "Completed": sum(r["status"] == "completed" for r in rows),
        "Failed": sum(r["status"] == "failed" for r in rows),
        "Tool attempts": sum(t["agent"] == "invoke_tool" for t in traces),
        "Permission denials": sum(t["status"] == "permission_denied" for t in traces),
    }
    for c, (label, v) in zip(st.columns(4), metrics.items(), strict=True):
        c.metric(label, v, border=True)
    selected = st.selectbox(
        "Inspect execution",
        rows,
        format_func=lambda r: (
            f"{r['started_at'][:19]} · {r['status']} · {r['execution_id']}"
        ),
    )
    if selected["trace"]:
        st.bar_chart(
            [
                {"stage": f"{e['step']:02}  {e['agent']}", "ms": e["duration_ms"]}
                for e in selected["trace"]
            ],
            x="stage",
            y="ms",
            horizontal=True,
            color="#127B79",
        )
        st.dataframe(selected["trace"], hide_index=True)
    st.download_button(
        "Download trace",
        json.dumps(selected, indent=2),
        "trace.json",
        "application/json",
    )


def run():
    st.title("Run a supervised task")
    st.caption("EXPLICIT MODE  /  UP TO THREE OPERATIONS  /  REPLAY CHECK")
    tools = request("tools")
    left, right = st.columns([1.1, 1], gap="large")
    with left:
        goal = st.text_input("Task objective", max_chars=500)
        document = st.text_area("Input document", height=180, max_chars=12000)
        st.caption(
            "Use plain text, a JSON object, or a JSON list of integers. Choose each operation below."
        )
    with right:
        size = st.selectbox("Number of operations", [1, 2, 3])
        actions = []
        for i in range(size):
            with st.container(border=True):
                tool = st.selectbox(f"Operation {i + 1}", list(tools), key=f"op{i}")
                spec = tools[tool]
                st.caption(spec["role"].upper() + " · " + spec["description"])
                args = {
                    k: st.text_input(k.title(), max_chars=120, key=f"arg{i}{k}")
                    for k in spec["arguments"]["properties"]
                }
                actions.append(
                    dict(tool=tool, arguments=args, source="previous" if i else "input")
                )
        if size > 1:
            st.caption("Each later operation receives the preceding result.")
    if st.button(
        "Run workflow", type="primary", disabled=not (goal.strip() and document)
    ):
        result = request("tasks", dict(goal=goal, document=document, actions=actions))
        st.success(
            f"Completed {result['steps']} steps · {result['model_calls']} model calls"
        )
        st.code(result["execution_id"])
        for obs in result["observations"]:
            with st.container(border=True):
                st.write(f"{obs['agent'].title()} · {obs['tool']} · {obs['check']}")
                if isinstance(obs["result"], (list, dict)):
                    st.json(obs["result"])
                else:
                    st.code(json.dumps(obs["result"]))


if page == "Research results":
    research()
elif not token:
    st.title("Supervisor console")
    st.info(
        "Enter the local operator token in the sidebar to run tasks and inspect traces."
    )
    st.write("The research results page is available without a token.")
elif page == "Execution history":
    history()
else:
    run()
