"""Opt-in browser regression. Use only against a disposable local stack."""

import os
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from playwright.sync_api import sync_playwright
from aegis_mesh_sdk import AegisClient, record_usage

ORIGIN = "http://127.0.0.1:8000"


def check():
    if os.environ.get("AEGIS_DISPOSABLE_STACK") != "1":
        raise RuntimeError("Requires an isolated test instance")
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("BROWSER_BIN"))
        page = browser.new_page(viewport=dict(width=1440, height=1000))
        page.set_default_timeout(13000)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(ORIGIN)

        def click(name):
            page.get_by_role("button", name=name, exact=True).first.click()

        def login(token):
            page.locator("input[name=token]").fill(token)
            click("Open workspace")
            page.locator(".fleet .live").wait_for()

        def credential():
            token = page.get_by_label("Access key").input_value()
            click("Done")
            return token

        def register(name, mode):
            click("Connect agent")
            page.get_by_label("Agent name").fill(name)
            page.get_by_label("Operation name").fill("inspect")
            page.get_by_label("Supervision mode").select_option(mode)
            click("Generate agent key")
            return credential()

        login(os.environ["MESH_OPERATOR_TOKEN"])
        click("Local lab & research")
        click("Research")
        page.get_by_text("SHAP contributions", exact=True).wait_for()
        click("Connected agents")
        click("Access")
        click("Create workspace")
        page.get_by_label("Workspace name").fill("Test " + uuid4().hex[:8])
        page.get_by_label("Administrator").fill("Test administrator")
        click("Issue credential")
        admin = credential()
        page.get_by_title("Sign out").click()
        login(admin)
        page.get_by_text("Connect your first agent").wait_for()
        first = register("workflow", "supervise")
        second = register("inspector", "observe")
        doc = Path("pyproject.toml").read_text()
        with AegisClient(ORIGIN, first) as main, AegisClient(ORIGIN, second) as other:

            @other.supervise(operation="inspect")
            def inspect(text):
                record_usage(tokens=0, cost_micros=0)
                return len(text)

            @main.supervise(operation="inspect")
            def workflow(text):
                return inspect(text)

            pool = ThreadPoolExecutor(1)
            try:
                work = pool.submit(workflow, doc)
                page.locator(".queue .item").first.click()
                assert not work.done()
                page.get_by_label("Decision reason").fill(
                    "Reviewed public project metadata"
                )
                click("Approve once")
                assert work.result(timeout=12) == len(doc)
            finally:
                pool.shutdown(wait=False, cancel_futures=True)
            page.locator(".react-flow__edge").first.wait_for()
            page.locator("tbody tr").nth(1).wait_for()
            page.get_by_text("inconclusive", exact=True).first.wait_for()
            page.wait_for_timeout(800)
            for item in (
                "Dependencies",
                "Analytics",
                "Verification",
                "Alerts",
                "Audit log",
                "Integration guide",
                "Policies",
            ):
                click(item)
            page.get_by_role("button", name="Edit policy").first.click()
            page.locator("dialog").get_by_label("Verification").select_option(
                "independent"
            )
            page.get_by_label("Reference check").select_option("absolute")
            page.get_by_label("Absolute tolerance").fill("0.1")
            click("Preview first rule")
            page.locator("dialog [role=status]").first.wait_for()
            click("Save revision")
            page.locator("dialog").wait_for(state="hidden")
            page.get_by_text("Policy v2").wait_for()
            click("Overview")
            page.get_by_title("Toggle theme").click()
            page.set_viewport_size(dict(width=390, height=844))
            page.wait_for_timeout(700)
            assert page.evaluate("document.documentElement.scrollWidth") <= 390
            assert page.locator(".react-flow__node").evaluate_all(
                "nodes => nodes.length === 2 && nodes.every(n => n.getBoundingClientRect().right <= 390)"
            )
            page.get_by_title("Navigation").click()
            click("Connected agents")
            page.get_by_role("heading", name="workflow").wait_for()
            assert not errors, errors
        browser.close()
        print(
            "Workspace, credentials, SDK, live review, trace graph, policy and mobile checks passed."
        )


if __name__ == "__main__":
    check()
