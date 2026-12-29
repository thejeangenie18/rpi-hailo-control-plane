import importlib.util
import json
import os
import re
import shlex
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from unittest.mock import patch
import urllib.request
from urllib.error import HTTPError


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Load server.py with a test state file so no real state is touched.
with patch.dict(os.environ, {"STATE_FILE": "/dev/null/rpi-hailo-control-plane-test"}):
    spec = importlib.util.spec_from_file_location(
        "rpi_hailo_control_plane", ROOT / "server.py"
    )
    assert spec is not None and spec.loader is not None
    server: Any = importlib.util.module_from_spec(spec)
    sys.modules["rpi_hailo_control_plane"] = server
    spec.loader.exec_module(server)


class MockUpstream(ThreadingHTTPServer):
    """Minimal mock of an Ollama-compatible upstream.

    fail_mode: None (normal), "502", "503", "504" -> return that HTTP
        status for every request.
    malformed: return invalid JSON body with HTTP 200.
    empty_body: return HTTP 200 with no body.
    """

    available: list[str]
    loaded: list[str]
    requests: list[tuple[str, dict[str, Any]]]
    fail_mode: str | None
    fail_ps: bool
    malformed: bool
    empty_body: bool

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        self.available = ["example-coder:1.5b", "example-agent:4b"]
        self.loaded = []
        self.requests = []
        self.fail_mode = None
        self.fail_ps = False
        self.malformed = False
        self.empty_body = False
        super().__init__(*args, **kwargs)


class MockUpstreamHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        pass

    @property
    def mock(self) -> MockUpstream:
        return self.server  # type: ignore[no-any-return]

    def _send(self, status: int, obj: Any) -> None:
        body = json.dumps(obj).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        path = self.path.split("?")[0]
        m = self.mock
        if m.fail_mode:
            self._send(int(m.fail_mode), {"error": "upstream down"})
            return
        if m.fail_ps and path == "/api/ps":
            self._send(503, {"error": "loaded-model probe unavailable"})
            return
        if m.malformed:
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b"{not valid json")
            return
        if m.empty_body:
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if path == "/api/version":
            self._send(200, {"version": "example-ollama 0.1.0"})
        elif path == "/api/tags":
            self._send(200, {"models": [{"name": name} for name in m.available]})
        elif path == "/api/ps":
            self._send(200, {"models": [
                {"name": m, "size": 1_000_000} for m in self.mock.loaded
            ]})
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self) -> None:
        path = self.path.split("?")[0]
        length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(length) if length else b""
        self.mock.requests.append((path, json.loads(body) if body else {}))
        m = self.mock
        if m.fail_mode:
            self._send(int(m.fail_mode), {"error": "upstream down"})
            return
        if m.malformed:
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b"{not valid json")
            return
        if m.empty_body:
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if path in ("/api/chat", "/api/generate", "/api/show"):
            model = "example-coder:1.5b"
            try:
                obj = json.loads(body) if body else {}
                model = str(obj.get("model", model))
            except ValueError:
                pass
            if json.loads(body or b"{}").get("keep_alive") == 0:
                if model in self.mock.loaded:
                    self.mock.loaded.remove(model)
            elif model not in self.mock.loaded:
                self.mock.loaded.append(model)
            self._send(200, {
                "model": model, "done": True,
                "message": {"role": "assistant", "content": "synthetic reply"},
            })
        else:
            self._send(404, {"error": "not found"})


def start_mock() -> MockUpstream:
    srv = MockUpstream(("127.0.0.1", 0), MockUpstreamHandler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv


def upstream_url(srv: MockUpstream) -> str:
    return f"http://127.0.0.1:{srv.server_address[1]}"


class ControlPlaneTests(unittest.TestCase):
    """End-to-end checks against a mocked upstream."""

    def setUp(self) -> None:
        self.upstream = start_mock()

    def tearDown(self) -> None:
        self.upstream.shutdown()
        self.upstream.server_close()

    def _server(self, *, open_store: bool = True, **env: str) -> Any:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        temp_path = Path(temp.name)
        merged = {
            "UPSTREAM_HOST": "127.0.0.1",
            "UPSTREAM_PORT": str(self.upstream.server_address[1]),
            "STATE_FILE": str(temp_path / "state.json"),
            "STORE_FILE": str(temp_path / "store.db"),
            "ARTIFACTS_DIR": str(temp_path / "artifacts"),
            **env,
        }
        with patch.dict(os.environ, merged, clear=False):
            spec = importlib.util.spec_from_file_location(
                "rpi_hailo_control_plane_test", ROOT / "server.py"
            )
            assert spec is not None and spec.loader is not None
            mod: Any = importlib.util.module_from_spec(spec)
            sys.modules["rpi_hailo_control_plane_test"] = mod
            spec.loader.exec_module(mod)
        if open_store:
            mod.STORE.open()
            self.addCleanup(mod.STORE.close)
        return mod

    def test_check_prints_effective_config_without_opening_store(self) -> None:
        mod = self._server(open_store=False)
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = mod.main(["--check"])
        self.assertEqual(rc, 0)
        out = buf.getvalue()
        self.assertIn("web:", out)
        self.assertIn("guard:", out)
        self.assertIn("upstream:", out)
        self.assertFalse(mod.STORE.store_path.exists())

    def test_health_and_status(self) -> None:
        mod = self._server()
        srv = mod.ThreadingHTTPServer(("127.0.0.1", 0), mod.CoderHandler)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            port = srv.server_address[1]
            import urllib.request
            with urllib.request.urlopen(
                f"http://127.0.0.1:{port}/api/health", timeout=5
            ) as r:
                data = json.loads(r.read())
            self.assertEqual(data["status"], "ok")
            self.assertIn("lock", data)
            conn = mod.STORE._conn_or_open()
            writes_before = conn.total_changes
            with urllib.request.urlopen(
                f"http://127.0.0.1:{port}/api/status", timeout=5
            ) as r:
                status = json.loads(r.read())
            self.assertIsNone(status["last_operation"])
            self.assertIsNone(status["last_verified_load"])
            self.assertEqual(conn.total_changes, writes_before)  # public GET is read-only
        finally:
            srv.shutdown()
            srv.server_close()

    def test_agents_home_panel(self) -> None:
        page = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
        self.assertRegex(page, r'<button(?=[^>]*id="tabAgents")(?=[^>]*aria-selected="true")[^>]*aria-controls="panelAgents"')
        self.assertRegex(page, r'<section(?![^>]*\bhidden\b)[^>]*id="panelAgents"')

    def test_counter_staff_have_art_and_text_alternatives(self) -> None:
        page = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
        block = page.split("const STAFF = {", 1)[1].split("\n};", 1)[0]
        staff = re.findall(r"^  (\w+): \{name: '([^']+)',(?: sign: '[^']+', signAlt: '[^']+',)? line: '[^']+',\s+alt: '([^']+)'\}", block, re.M)
        self.assertEqual([s[0] for s in staff], ["gary", "barb", "doug", "pixel"])
        for ident, name, alt in staff:
            symbol = re.search(rf'<symbol id="{ident}"[^>]*>(.*?)</symbol>', page, re.S)
            assert symbol is not None
            art = (ROOT / "assets" / "characters" / f"{ident}.svg").read_text(encoding="utf-8")
            self.assertIn(symbol.group(1).strip(), art)
            self.assertIn(f">{name}</title>", art)
            self.assertIn(alt, art)

    def test_readme_banner_has_alt_text(self) -> None:
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        banner = re.search(r"!\[([^\]]*)\]\(assets/banner\.png\)", readme)
        assert banner is not None
        self.assertIn("Agent DMV", banner.group(1))
        self.assertTrue((ROOT / "assets" / "banner.png").is_file())

    def test_general_agent_selection_and_legacy_state(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        state = Path(tmp.name) / "state.json"
        state.write_text('{"active_agent":"dashboard","lock":false}', encoding="utf-8")
        mod = self._server(STATE_FILE=str(state))
        mod.load_state()
        srv = ThreadingHTTPServer(("127.0.0.1", 0), mod.CoderHandler)
        self.addCleanup(srv.server_close)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        base = f"http://127.0.0.1:{srv.server_port}/api/"

        def request(path: str, **payload: Any) -> dict[str, Any]:
            body = json.dumps(payload).encode() if payload else None
            req = urllib.request.Request(base + path, data=body, headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=5) as response:
                return json.load(response)

        roster = request("agents")
        self.assertEqual([a["agent"] for a in roster["agents"]], ["coding", "general"])
        self.assertEqual(roster["active_agent"], "general")
        self.assertTrue(roster["agents"][1]["active"])
        self.assertEqual(json.loads(state.read_text())["active_agent"], "dashboard")  # GET is read-only
        for agent, locked in (("coding", True), ("general", False)):
            selected = request("select-agent", agent=agent)
            self.assertEqual(selected["agent"], agent)
            self.assertEqual(selected["lock"], locked)
            self.assertEqual(request("agents")["active_agent"], agent)
            self.assertEqual(json.loads(state.read_text())["active_agent"], agent)
        request("lock", locked=True)
        self.assertEqual(request("lock", locked=False)["active_agent"], "general")
        request("lock", locked=True)
        self.assertEqual(request("unload", unlock=True)["active_agent"], "general")
        self.assertEqual(request("agents")["active_agent"], "general")

    def test_lock_keeps_agent_and_uncertainty(self) -> None:
        mod = self._server()
        mod._active_agent, mod._upstream_uncertain = "coding", True
        srv = mod.ThreadingHTTPServer(("127.0.0.1", 0), mod.CoderHandler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        for locked in (True, False):
            req = urllib.request.Request(
                f"http://127.0.0.1:{srv.server_port}/api/lock",
                data=json.dumps({"locked": locked}).encode(),
                headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=5) as response:
                reply = json.load(response)
            self.assertEqual((reply["locked"], reply["active_agent"]), (locked, "coding"))
        self.assertTrue(mod._upstream_uncertain)

    def test_lock_then_refuse_inference(self) -> None:
        mod = self._server()
        srv = mod.ThreadingHTTPServer(("127.0.0.1", 0), mod.CoderHandler)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            port = srv.server_address[1]
            import urllib.request
            # Lock.
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/lock",
                data=json.dumps({"locked": True}).encode(),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5) as r:
                self.assertEqual(r.status, 200)
            # Inference POST refused.
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/chat",
                data=json.dumps({"model": "example-coder:1.5b",
                                 "messages": [{"role": "user", "content": "hi"}]}).encode(),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(HTTPError) as cm:
                urllib.request.urlopen(req, timeout=5)
            self.assertEqual(cm.exception.code, 503)
        finally:
            srv.shutdown()
            srv.server_close()

    def test_load_unload(self) -> None:
        mod = self._server()
        srv = mod.ThreadingHTTPServer(("127.0.0.1", 0), mod.CoderHandler)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            port = srv.server_address[1]
            import urllib.request
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/load",
                data=json.dumps({"model": "example-coder:1.5b",
                                 "auto_lock": True}).encode(),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=10) as r:
                data = json.loads(r.read())
            self.assertTrue(data["loaded"])
            self.assertTrue(data["verified"])
            self.assertEqual(data["model"], "example-coder:1.5b")
            self.assertTrue(data["operation_id"].startswith("op-"))
            receipt = mod.STORE.latest_operation()
            self.assertIsNotNone(receipt)
            self.assertEqual((receipt["action"], receipt["outcome"]), ("load", "verified"))
        finally:
            srv.shutdown()
            srv.server_close()

    def test_ticket_count_counts_requests_not_loads(self) -> None:
        mod = self._server()
        web = ThreadingHTTPServer(("127.0.0.1", 0), mod.CoderHandler)
        guard = ThreadingHTTPServer(("127.0.0.1", 0), mod.GuardHandler)
        for srv in (web, guard):
            self.addCleanup(srv.server_close)
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            self.addCleanup(srv.shutdown)

        def post(srv: Any, path: str, payload: dict[str, Any]) -> None:
            req = urllib.request.Request(
                f"http://127.0.0.1:{srv.server_port}{path}",
                data=json.dumps(payload).encode(),
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=5) as response:
                response.read()

        post(web, "/api/load", {"model": "example-agent:4b", "auto_lock": False})
        self.assertEqual(mod.MODEL_METRICS.snapshot()["total"]["requests"], 0)
        post(web, "/api/chat", {"model": "example-agent:4b"})
        post(guard, "/api/chat", {"model": "example-agent:4b"})
        self.assertEqual(mod.MODEL_METRICS.snapshot()["total"]["requests"], 2)

    def test_missing_model_preflight_preserves_current_model_and_guard(self) -> None:
        mod = self._server()
        mod._active_agent = "coding"
        mod._lock = True
        self.upstream.loaded = ["example-coder:1.5b"]
        self.upstream.available.remove("example-agent:4b")
        srv = ThreadingHTTPServer(("127.0.0.1", 0), mod.CoderHandler)
        self.addCleanup(srv.server_close)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)

        req = urllib.request.Request(
            f"http://127.0.0.1:{srv.server_port}/api/select-agent",
            data=json.dumps({"agent": "general"}).encode(),
            headers={"Content-Type": "application/json"},
        )
        with self.assertRaises(HTTPError) as caught:
            urllib.request.urlopen(req, timeout=5)
        detail = caught.exception.read().decode("utf-8", errors="replace")
        self.assertEqual(caught.exception.code, 409, detail)
        self.assertEqual(self.upstream.loaded, ["example-coder:1.5b"])
        self.assertEqual(self.upstream.requests, [])  # no unload or load POST
        self.assertEqual((mod._active_agent, mod._lock, mod._upstream_uncertain),
                         ("coding", True, False))
        receipt = mod.STORE.latest_operation()
        self.assertIsNotNone(receipt)
        self.assertEqual((receipt["action"], receipt["target"], receipt["outcome"]),
                         ("select-agent", "example-agent:4b", "blocked"))
        self.assertEqual(receipt["reason"], "model_not_installed")

    def test_loaded_model_probe_failure_blocks_load_before_mutation(self) -> None:
        mod = self._server()
        self.upstream.loaded = ["example-coder:1.5b"]
        self.upstream.fail_ps = True
        mod._active_agent = "coding"
        mod._lock = True
        srv = ThreadingHTTPServer(("127.0.0.1", 0), mod.CoderHandler)
        self.addCleanup(srv.server_close)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)

        req = urllib.request.Request(
            f"http://127.0.0.1:{srv.server_port}/api/load",
            data=json.dumps({"model": "example-agent:4b"}).encode(),
            headers={"Content-Type": "application/json"},
        )
        with self.assertRaises(HTTPError) as caught:
            urllib.request.urlopen(req, timeout=5)
        self.assertEqual(caught.exception.code, 503)
        self.assertEqual(self.upstream.loaded, ["example-coder:1.5b"])
        self.assertEqual(self.upstream.requests, [])  # no unload or load POST
        self.assertEqual((mod._active_agent, mod._lock, mod._upstream_uncertain),
                         ("coding", True, False))
        receipt = mod.STORE.latest_operation()
        self.assertIsNotNone(receipt)
        self.assertEqual((receipt["action"], receipt["outcome"], receipt["reason"]),
                         ("load", "blocked", "model_preflight_unavailable"))

    def test_unload_verification_failure_marks_upstream_uncertain(self) -> None:
        mod = self._server()
        self.upstream.loaded = ["example-coder:1.5b"]
        self.upstream.fail_ps = True
        srv = ThreadingHTTPServer(("127.0.0.1", 0), mod.CoderHandler)
        self.addCleanup(srv.server_close)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)

        req = urllib.request.Request(
            f"http://127.0.0.1:{srv.server_port}/api/unload",
            data=json.dumps({"model": "example-coder:1.5b"}).encode(),
            headers={"Content-Type": "application/json"},
        )
        with self.assertRaises(HTTPError) as caught:
            urllib.request.urlopen(req, timeout=5)
        self.assertEqual(caught.exception.code, 503)
        self.assertEqual(self.upstream.loaded, [])  # unload ran, verification failed
        self.assertTrue(mod._upstream_uncertain)
        receipt = mod.STORE.latest_operation()
        self.assertIsNotNone(receipt)
        self.assertEqual((receipt["action"], receipt["stage"],
                          receipt["outcome"], receipt["reason"]),
                         ("unload", "perform", "failed", "unload_failed"))

    def test_loaded_model_probe_rejects_malformed_models_field(self) -> None:
        mod = self._server(open_store=False)
        with patch.object(
            mod,
            "_upstream_request",
            return_value=(200, {}, b'{"models":{}}'),
        ):
            with self.assertRaises(mod.UpstreamError):
                mod.loaded_model_names()

    def test_load_receipt_finalization_failure_marks_state_uncertain(self) -> None:
        mod = self._server()
        finish = mod.STORE.finish_operation
        failed_once = False

        def fail_verified_once(
            operation_id: str,
            outcome: str,
            stage: str,
            **kwargs: Any,
        ) -> None:
            nonlocal failed_once
            if outcome == "verified" and not failed_once:
                failed_once = True
                raise mod.StoreError("injected receipt finalization failure")
            finish(operation_id, outcome, stage, **kwargs)

        srv = ThreadingHTTPServer(("127.0.0.1", 0), mod.CoderHandler)
        self.addCleanup(srv.server_close)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        req = urllib.request.Request(
            f"http://127.0.0.1:{srv.server_port}/api/load",
            data=json.dumps({"model": "example-coder:1.5b", "auto_lock": True}).encode(),
            headers={"Content-Type": "application/json"},
        )
        with patch.object(mod.STORE, "finish_operation", side_effect=fail_verified_once):
            with self.assertRaises(HTTPError) as caught:
                urllib.request.urlopen(req, timeout=5)
        self.assertEqual(caught.exception.code, 503)
        self.assertTrue(failed_once)
        self.assertEqual(self.upstream.loaded, ["example-coder:1.5b"])
        self.assertTrue(mod._upstream_uncertain)
        self.assertTrue(json.loads(mod.STATE_PATH.read_text())["upstream_uncertain"])
        receipt = mod.STORE.latest_operation()
        self.assertIsNotNone(receipt)
        self.assertEqual((receipt["action"], receipt["outcome"], receipt["reason"]),
                         ("load", "failed", "load_failed"))

    def test_recover_requires_reachable_upstream_and_records_receipt(self) -> None:
        mod = self._server()
        mod._upstream_uncertain = True
        mod._in_flight = True
        srv = ThreadingHTTPServer(("127.0.0.1", 0), mod.CoderHandler)
        self.addCleanup(srv.server_close)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)

        def recover() -> tuple[int, dict[str, Any]]:
            req = urllib.request.Request(
                f"http://127.0.0.1:{srv.server_port}/api/recover",
                data=json.dumps({"confirm": True}).encode(),
                headers={"Content-Type": "application/json"},
            )
            try:
                with urllib.request.urlopen(req, timeout=5) as response:
                    return response.status, json.load(response)
            except HTTPError as exc:
                return exc.code, json.load(exc)

        self.upstream.fail_mode = "503"
        status, reply = recover()
        self.assertEqual(status, 503)
        self.assertTrue(reply["upstream_uncertain"])
        self.assertTrue(mod._in_flight)
        receipt = mod.STORE.latest_operation()
        self.assertEqual((receipt["action"], receipt["outcome"], receipt["reason"]),
                         ("recover", "blocked", "upstream_unreachable"))

        self.upstream.fail_mode = None
        status, reply = recover()
        self.assertEqual(status, 200)
        self.assertTrue(reply["verified"])
        self.assertFalse(reply["upstream_uncertain"])
        self.assertFalse(mod._in_flight)
        receipt = mod.STORE.latest_operation()
        self.assertEqual((receipt["action"], receipt["outcome"]), ("recover", "verified"))

    def test_select_and_unload_reach_the_backend(self) -> None:
        mod = self._server()
        srv = ThreadingHTTPServer(("127.0.0.1", 0), mod.CoderHandler)
        self.addCleanup(srv.server_close)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)

        def post(path: str, **payload: Any) -> None:
            req = urllib.request.Request(
                f"http://127.0.0.1:{srv.server_port}/api/{path}",
                data=json.dumps(payload).encode(),
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=5) as response:
                response.read()

        post("select-agent", agent="coding")
        self.assertEqual(self.upstream.loaded, ["example-coder:1.5b"])
        post("select-agent", agent="general")
        self.assertEqual(self.upstream.loaded, ["example-agent:4b"])
        verified_load = mod.STORE.latest_verified_load()
        self.assertEqual(verified_load["model"], "example-agent:4b")
        post("unload", model="example-agent:4b")
        self.assertEqual(self.upstream.loaded, [])
        receipt = mod.STORE.latest_operation()
        self.assertEqual((receipt["action"], receipt["outcome"]), ("unload", "verified"))
        self.assertEqual(receipt["verification"], "model_absent_after_unload")

        self.upstream.fail_mode = "503"
        with self.assertRaises(HTTPError) as caught:
            post("select-agent", agent="coding")
        self.assertEqual(caught.exception.code, 503)
        self.assertFalse(mod._upstream_uncertain)  # preflight failed before backend mutation
        self.assertFalse(mod._lock)

    def test_optional_clip_step_wraps_a_load(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        record = Path(tmp.name) / "clip.log"

        def cmd(word: str) -> str:
            code = f"open({str(record)!r}, 'a').write('{word} ')"
            return shlex.join([sys.executable, "-c", code])

        mod = self._server(CLIP_RELEASE_CMD=cmd("release"), CLIP_RESUME_CMD=cmd("resume"))
        mod.load_verified("example-coder:1.5b")
        self.assertEqual(record.read_text(), "release resume ")
        mod.load_verified("example-coder:1.5b")  # already loaded: no step
        self.assertEqual(record.read_text(), "release resume ")

        mod.CLIP_RELEASE_CMD = shlex.join([sys.executable, "-c", "raise SystemExit(1)"])
        with self.assertRaises(mod.UpstreamError):
            mod.load_verified("example-agent:4b")
        self.assertEqual(self.upstream.loaded, ["example-coder:1.5b"])  # untouched

    def test_only_one_request_holds_the_slot(self) -> None:
        mod = self._server()
        self.assertTrue(mod._claim())
        self.assertFalse(mod._claim())

    def test_reply_metrics_become_tokens_and_speed(self) -> None:
        mod = self._server()
        ollama = b'{"done":false}\n{"done":true,"eval_count":20,"total_duration":2000000000}'
        openai = b'{"usage":{"prompt_tokens":5,"completion_tokens":10}}'
        mod.MODEL_METRICS.record("m", **mod._response_metrics(ollama))
        mod.MODEL_METRICS.record("m", **mod._response_metrics(openai))
        model = mod.MODEL_METRICS.snapshot()["models"]["m"]
        self.assertEqual(model["tokens"], {"prompt": 5, "completion": 30, "total": 35})
        self.assertEqual(model["tokens_per_second"], 10.0)  # untimed reply excluded

    def test_monitor_table_is_parsed(self) -> None:
        mod = self._server()
        titles = [title for _, title in mod._MONITOR_COLUMNS]
        values = ["pci/0000:01:00.0", "HAILO10H", "1.0", "2.0", "40.1",
                  "2894 / 7221", "49.0", "801"]
        table = "".join(t.ljust(30) for t in titles) + "\n----\n" + \
                "".join(v.ljust(30) for v in values) + "\n"
        npu = mod._parse_monitor("\x1b[2J" + table)
        self.assertEqual(npu["temperature_c"], 49.0)
        self.assertEqual((npu["ram_used_mb"], npu["ram_total_mb"]), (2894, 7221))
        self.assertIsNone(mod._parse_monitor("no table"))

    def test_config_hash_is_deterministic(self) -> None:
        mod = self._server()
        h1 = mod.config_hash()
        h2 = mod.config_hash()
        self.assertEqual(h1, h2)
        self.assertEqual(len(h1), 16)
        self.assertTrue(all(c in "0123456789abcdef" for c in h1))

    def test_config_hash_changes_with_config(self) -> None:
        mod = self._server()
        h1 = mod.config_hash()
        mod.CODER_MODEL = "other-model:1.0"
        h2 = mod.config_hash()
        self.assertNotEqual(h1, h2)

    def test_verify_startup_passes_with_defaults(self) -> None:
        mod = self._server()
        # Should not raise with placeholder defaults.
        mod.verify_startup()

    # -- MockUpstream failure-mode tests ----------------------------------

    def test_upstream_502_passes_through(self) -> None:
        """Upstream returning 502 should pass through as 502 from the control plane."""
        self.upstream.fail_mode = "502"
        mod = self._server()
        srv = mod.ThreadingHTTPServer(("127.0.0.1", 0), mod.CoderHandler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        port = srv.server_address[1]
        import urllib.request
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/tags",
            headers={"Content-Type": "application/json"},
        )
        with self.assertRaises(HTTPError) as cm:
            urllib.request.urlopen(req, timeout=5)
        self.assertEqual(cm.exception.code, 502)

    def test_upstream_504_passes_through(self) -> None:
        """Upstream returning 504 should pass through as 504 from the control plane."""
        self.upstream.fail_mode = "504"
        mod = self._server()
        srv = mod.ThreadingHTTPServer(("127.0.0.1", 0), mod.CoderHandler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        port = srv.server_address[1]
        import urllib.request
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/version",
            headers={"Content-Type": "application/json"},
        )
        with self.assertRaises(HTTPError) as cm:
            urllib.request.urlopen(req, timeout=5)
        self.assertEqual(cm.exception.code, 504)

    def test_upstream_malformed_json(self) -> None:
        """Upstream returning invalid JSON should not crash the control plane."""
        self.upstream.malformed = True
        mod = self._server()
        srv = mod.ThreadingHTTPServer(("127.0.0.1", 0), mod.CoderHandler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        port = srv.server_address[1]
        import urllib.request
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/tags",
            headers={"Content-Type": "application/json"},
        )
        # The control plane passes the upstream response through unchanged.
        with urllib.request.urlopen(req, timeout=5) as r:
            self.assertEqual(r.status, 200)

    def test_upstream_empty_response(self) -> None:
        """Upstream returning an empty 200 body should not crash the control plane."""
        self.upstream.empty_body = True
        mod = self._server()
        srv = mod.ThreadingHTTPServer(("127.0.0.1", 0), mod.CoderHandler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        port = srv.server_address[1]
        import urllib.request
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/version",
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=5) as r:
            self.assertEqual(r.status, 200)

    def test_upstream_connection_refused(self) -> None:
        """No upstream listening should surface as 503 from the control plane."""
        import socket
        # Find a free port, then close the socket so nothing listens on it.
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.bind(("127.0.0.1", 0))
        refused_port = sock.getsockname()[1]
        sock.close()
        mod = self._server(UPSTREAM_HOST="127.0.0.1", UPSTREAM_PORT=str(refused_port))
        srv = mod.ThreadingHTTPServer(("127.0.0.1", 0), mod.CoderHandler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        port = srv.server_address[1]
        import urllib.request
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/tags",
            headers={"Content-Type": "application/json"},
        )
        with self.assertRaises(HTTPError) as cm:
            urllib.request.urlopen(req, timeout=5)
        self.assertEqual(cm.exception.code, 503)


if __name__ == "__main__":
    unittest.main()
