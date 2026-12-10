"""Inventory behavior tests; all HTTP is mocked, no model/terminal is started."""

import io
import json
import stat
import tempfile
import unittest
from http.client import IncompleteRead
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.error import HTTPError, URLError

from tools import local_inventory as inventory


class InventoryHttpTests(unittest.TestCase):
    def read(self, payload, endpoint="/api/tags"):
        response = io.BytesIO(payload)
        response.status = 200
        opener = Mock()
        opener.open.return_value = response
        with patch.object(inventory, "build_opener", return_value=opener) as factory:
            result = inventory.read_ollama(endpoint)
        return result, opener, factory

    def test_tags_only_uses_loopback_get_without_body_or_proxy(self):
        payload = {"models": [{"name": "synthetic:tiny", "size": 42,
                               "digest": "private-unused-value"}]}
        result, opener, factory = self.read(json.dumps(payload).encode())
        self.assertEqual(result, {"status": "OK", "count": 1,
                                  "models": [{"name": "synthetic:tiny", "size_bytes": 42}]})
        request = opener.open.call_args.args[0]
        self.assertEqual(request.full_url, "http://127.0.0.1:11434/api/tags")
        self.assertEqual(request.get_method(), "GET")
        self.assertIsNone(request.data)
        self.assertEqual(opener.open.call_args.kwargs, {"timeout": 3})
        self.assertEqual(factory.call_args.args[0].proxies, {})
        self.assertIsInstance(factory.call_args.args[1], inventory.NoRedirects)
        self.assertNotIn("private-unused-value", json.dumps(result))

    def test_version_and_empty_models_are_valid(self):
        self.assertEqual(self.read(b'{"version":"0.99.0"}', "/api/version")[0],
                         {"status": "OK", "version": "0.99.0"})
        self.assertEqual(self.read(b'{"models":[]}')[0]["count"], 0)

    def test_other_endpoints_are_rejected_before_any_http(self):
        with patch.object(inventory, "build_opener") as opener:
            for endpoint in ("/api/generate", "/api/pull", "http://example.test", "/api/tags?x=1"):
                with self.subTest(endpoint=endpoint), self.assertRaises(ValueError):
                    inventory.read_ollama(endpoint)
            opener.assert_not_called()

    def test_redirects_are_never_followed_and_errors_hide_urls(self):
        handler = inventory.NoRedirects()
        self.assertIsNone(handler.redirect_request(None, None, 302, "", {}, "https://example.test"))
        for status, expected in ((302, "REDIRECT_BLOCKED"), (307, "REDIRECT_BLOCKED"), (500, "HTTP_ERROR")):
            with self.subTest(status=status), patch.object(inventory, "build_opener") as factory:
                factory.return_value.open.side_effect = HTTPError("private-url", status, "private-message", {}, None)
                self.assertEqual(inventory.read_ollama("/api/tags"),
                                 {"status": expected, "http_status": status})

    def test_unavailable_hides_raw_error_details(self):
        with patch.object(inventory, "build_opener") as factory:
            factory.return_value.open.side_effect = URLError("private-user-or-path")
            self.assertEqual(inventory.read_ollama("/api/tags"),
                             {"status": "UNAVAILABLE", "error_type": "URLError"})

    def test_truncated_http_body_is_reported_without_partial_content(self):
        with patch.object(inventory, "build_opener") as factory:
            response = factory.return_value.open.return_value.__enter__.return_value
            response.status = 200
            response.read.side_effect = IncompleteRead(b"private-partial-content", 100)
            self.assertEqual(inventory.read_ollama("/api/tags"),
                             {"status": "MALFORMED_HTTP_RESPONSE", "error_type": "IncompleteRead"})

    def test_malformed_schema_json_and_utf8_fail_cleanly(self):
        payloads = (b"invalid", b"\xff", b"[]", b"{}", b'{"models":null}',
                    b'{"models":[1]}', b'{"models":[{"name":"x","size":true}]}',
                    b'{"models":[{"name":"x","size":-1}]}')
        for payload in payloads:
            with self.subTest(payload=payload):
                self.assertEqual(self.read(payload)[0], {"status": "MALFORMED_RESPONSE"})
        self.assertEqual(self.read(b'{"version":1}', "/api/version")[0]["status"], "MALFORMED_RESPONSE")

    def test_response_read_is_bounded(self):
        with patch.object(inventory, "MAX_RESPONSE_BYTES", 12):
            result, _, _ = self.read(b" " * 100)
        self.assertEqual(result, {"status": "RESPONSE_TOO_LARGE"})


class InventoryFilesystemTests(unittest.TestCase):
    def test_only_skill_parent_names_are_reported_no_contents_or_paths(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            skill = root / "group" / "safe-name"
            skill.mkdir(parents=True)
            (skill / "SKILL.md").write_text("PRIVATE DO NOT READ", encoding="utf-8")
            (root / "secret.env").write_text("PRIVATE SECRET", encoding="utf-8")
            with patch.object(Path, "read_text", side_effect=AssertionError("No file reads")):
                result = inventory.scan_skills(root, "custom_1")
            self.assertEqual(result["skills"], ["safe-name"])
            self.assertEqual(result["status"], "OK")
            self.assertNotIn(folder, json.dumps(result))
            self.assertNotIn("PRIVATE", json.dumps(result))

    def test_missing_root_and_non_directory_are_explicit(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            self.assertEqual(inventory.scan_skills(root / "absent", "x")["status"], "MISSING")
            file = root / "file"
            file.touch()
            self.assertEqual(inventory.scan_skills(file, "x")["status"], "NOT_DIRECTORY")

    def test_permission_error_is_partial_and_contains_no_path(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(inventory.os, "scandir", side_effect=PermissionError("private-path")):
                result = inventory.scan_skills(Path(folder), "x")
        self.assertEqual(result["status"], "PARTIAL")
        self.assertEqual(result["issues"], ["PermissionError"])

    def test_depth_and_entry_limits_are_explicit(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "a" / "b").mkdir(parents=True)
            with patch.object(inventory, "MAX_DEPTH", 0):
                self.assertIn("depth_limit_reached", inventory.scan_skills(root, "x")["issues"])
            with patch.object(inventory, "MAX_ENTRIES_PER_ROOT", 1):
                result = inventory.scan_skills(root, "x")
                self.assertIn("entry_limit_reached", result["issues"])
                self.assertLessEqual(result["entries_checked"], 1)

    def test_symlink_and_windows_junction_metadata_are_skipped(self):
        for info in (SimpleNamespace(st_mode=stat.S_IFLNK),
                     SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=0x400)):
            with self.subTest(info=info), patch.object(Path, "lstat", return_value=info), \
                    patch.object(inventory.os, "scandir") as scanner:
                result = inventory.scan_skills(Path("synthetic-root"), "x")
                self.assertEqual(result["status"], "SKIPPED_LINK")
                scanner.assert_not_called()

    def test_collector_has_two_read_only_endpoints_and_no_absolute_paths(self):
        with patch.object(inventory, "read_ollama", return_value={"status": "UNAVAILABLE"}) as http, \
                patch.object(inventory, "scan_skills", side_effect=lambda path, label: {"root": label}), \
                patch.object(inventory.shutil, "which", return_value="private-executable-path"):
            result = inventory.collect_inventory([Path("private-custom-root")])
        self.assertEqual([call.args[0] for call in http.call_args_list], ["/api/version", "/api/tags"])
        self.assertEqual(result["executables_present"], {"ollama": True, "git": True})
        self.assertEqual([x["root"] for x in result["skills"]], ["codex", "agents", "claude", "custom_1"])
        self.assertNotIn("private-", json.dumps(result))
        with self.assertRaises(ValueError):
            inventory.collect_inventory([Path("x")] * 11)


if __name__ == "__main__":
    unittest.main()
