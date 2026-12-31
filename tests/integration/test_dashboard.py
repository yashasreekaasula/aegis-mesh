from pathlib import Path
import pytest


def test_public_report():
    app = (
        pytest.importorskip("streamlit.testing.v1")
        .AppTest.from_file(str(Path("dashboard/app.py").resolve()))
        .run(timeout=20)
    )
    assert not app.exception
    app.radio[0].set_value("Research results").run()
    assert not app.exception
    assert [m.value for m in app.metric] == [
        "175 / 200",
        "192 / 200",
        "191 / 200",
        "191 / 200",
    ]


def test_full_stack(monkeypatch):
    import os
    import secrets
    import socket
    import threading
    import time
    import uvicorn

    if not os.getenv("TEST_PG_URL"):
        pytest.skip("requires isolated PostgreSQL")
    app_test = pytest.importorskip("streamlit.testing.v1").AppTest
    from aegis_mesh.database.audit import migrate
    from aegis_mesh.main import app

    token = secrets.token_hex(24)
    monkeypatch.setenv("MESH_OPERATOR_TOKEN", token)
    monkeypatch.setenv("MESH_DATABASE_URL", os.environ["TEST_PG_URL"])
    migrate()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        monkeypatch.setenv("MESH_API_URL", f"http://127.0.0.1:{sock.getsockname()[1]}")
        server = uvicorn.Server(
            uvicorn.Config(app, log_config=None, log_level="error", ws="none")
        )
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.05)
            assert server.started
            ui = app_test.from_file(str(Path("dashboard/app.py").resolve())).run(
                timeout=20
            )
            ui.text_input[0].set_value(token).run()
            assert not ui.exception and not ui.error
            ui.selectbox[1].set_value("text_stats").run()
            next(w for w in ui.text_input if w.label == "Task objective").set_value(
                "count"
            )
            ui.text_area[0].set_value(Path("pyproject.toml").read_text())
            ui.run()
            ui.button[0].click().run()
            assert not ui.exception and len(ui.success) == 1
            execution_id = ui.code[0].value
            ui.radio[0].set_value("Execution history").run()
            assert not ui.exception and not ui.error
            assert ui.selectbox[0].value["execution_id"] == execution_id
        finally:
            server.should_exit = True
            thread.join(5)
