"""Read-only local inventory; run on the computer whose installs you need to see.

Python 3.11+, standard library only. Prints JSON to stdout, never saves a file.
Makes only two loopback GET requests; never loads/pulls a model or trades.
Skill names and model names can still be private: review output before sharing.
Directory scans skip symlinks/reparse points, but are not a hostile-filesystem
sandbox; do not scan directories being changed by an untrusted process.
"""

import argparse
import json
import os
import platform
import shutil
import stat
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


BASE_URL = "http://127.0.0.1:11434"
TIMEOUT_SECONDS = 3
MAX_RESPONSE_BYTES = 1024 * 1024
MAX_ENTRIES_PER_ROOT = 5000
MAX_DEPTH = 6
MAX_CUSTOM_ROOTS = 10


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def read_ollama(endpoint: str) -> dict:
    """Read one allowlisted endpoint; do not expose raw bodies/error messages."""
    if endpoint not in ("/api/version", "/api/tags"):
        raise ValueError("Only version and model-list endpoints are allowed")
    opener = build_opener(ProxyHandler({}), NoRedirects())
    request = Request(BASE_URL + endpoint, headers={"Accept": "application/json"},
                      method="GET")
    try:
        with opener.open(request, timeout=TIMEOUT_SECONDS) as response:
            if response.status != 200:
                return {"status": "HTTP_ERROR", "http_status": response.status}
            body = response.read(MAX_RESPONSE_BYTES + 1)
        if len(body) > MAX_RESPONSE_BYTES:
            return {"status": "RESPONSE_TOO_LARGE"}
        payload = json.loads(body.decode("utf-8"))
        if not isinstance(payload, dict):
            return {"status": "MALFORMED_RESPONSE"}
        if endpoint == "/api/version":
            version = payload.get("version")
            if not isinstance(version, str) or not 0 < len(version) <= 128:
                return {"status": "MALFORMED_RESPONSE"}
            return {"status": "OK", "version": version}
        models = payload.get("models")
        if not isinstance(models, list) or len(models) > 1000:
            return {"status": "MALFORMED_RESPONSE"}
        selected = []
        for model in models:
            if not isinstance(model, dict):
                return {"status": "MALFORMED_RESPONSE"}
            name, size = model.get("name"), model.get("size")
            if (not isinstance(name, str) or not 0 < len(name) <= 256
                    or type(size) is not int or not 0 <= size <= 2**63 - 1):
                return {"status": "MALFORMED_RESPONSE"}
            selected.append({"name": name, "size_bytes": size})
        return {"status": "OK", "count": len(selected), "models": selected}
    except HTTPError as exc:
        return {"status": "REDIRECT_BLOCKED" if 300 <= exc.code < 400 else "HTTP_ERROR",
                "http_status": exc.code}
    except (URLError, TimeoutError, OSError) as exc:
        return {"status": "UNAVAILABLE", "error_type": type(exc).__name__}
    except HTTPException as exc:
        return {"status": "MALFORMED_HTTP_RESPONSE", "error_type": type(exc).__name__}
    except (ValueError, UnicodeError, RecursionError):
        return {"status": "MALFORMED_RESPONSE"}


def _is_link(info: os.stat_result) -> bool:
    # Reparse points include Windows junctions, which are not always symlinks.
    return (stat.S_ISLNK(info.st_mode)
            or bool(getattr(info, "st_file_attributes", 0) & 0x400))


def scan_skills(root: Path, label: str) -> dict:
    """Find parent directory names of SKILL.md files, without reading contents."""
    result = {"root": label, "status": "OK", "complete": True,
              "count": 0, "skills": [], "entries_checked": 0,
              "links_skipped": 0, "issues": []}
    try:
        root_info = root.lstat()
    except OSError as exc:
        result.update(status="MISSING" if isinstance(exc, FileNotFoundError) else "UNAVAILABLE",
                      complete=False, issues=[type(exc).__name__])
        return result
    if _is_link(root_info):
        result.update(status="SKIPPED_LINK", complete=False, links_skipped=1)
        return result
    if not stat.S_ISDIR(root_info.st_mode):
        result.update(status="NOT_DIRECTORY", complete=False)
        return result

    issues = set()
    pending = [(root, 0)]
    while pending and result["entries_checked"] < MAX_ENTRIES_PER_ROOT:
        directory, depth = pending.pop()
        try:
            # Recheck queued directories before opening them.
            if _is_link(directory.lstat()):
                result["links_skipped"] += 1
                continue
            with os.scandir(directory) as entries:
                for entry in entries:
                    if result["entries_checked"] >= MAX_ENTRIES_PER_ROOT:
                        issues.add("entry_limit_reached")
                        break
                    result["entries_checked"] += 1
                    try:
                        info = entry.stat(follow_symlinks=False)
                    except OSError as exc:
                        issues.add(type(exc).__name__)
                        continue
                    if _is_link(info):
                        result["links_skipped"] += 1
                    elif stat.S_ISDIR(info.st_mode):
                        if depth < MAX_DEPTH:
                            pending.append((Path(entry.path), depth + 1))
                        else:
                            issues.add("depth_limit_reached")
                    elif entry.name == "SKILL.md" and stat.S_ISREG(info.st_mode):
                        result["skills"].append(directory.name)
        except OSError as exc:
            issues.add(type(exc).__name__)
    if pending:
        issues.add("entry_limit_reached")
    if result["links_skipped"]:
        issues.add("links_or_reparse_points_skipped")
    result["skills"].sort()
    result["count"] = len(result["skills"])
    result["issues"] = sorted(issues)
    if issues:
        result.update(status="PARTIAL", complete=False)
    return result


def collect_inventory(custom_roots: list[Path] | None = None) -> dict:
    extra = custom_roots or []
    if len(extra) > MAX_CUSTOM_ROOTS:
        raise ValueError("At most 10 additional skill roots are allowed")
    home = Path.home()
    roots = [(home / ".codex" / "skills", "codex"),
             (home / ".agents" / "skills", "agents"),
             (home / ".claude" / "skills", "claude")]
    roots.extend((path, f"custom_{index}") for index, path in enumerate(extra, 1))
    return {
        "schema_version": 1,
        "scope": "this_computer_only",
        "read_only": True,
        "os": platform.system(),
        "python_version": platform.python_version(),
        "executables_present": {name: shutil.which(name) is not None
                                for name in ("ollama", "git")},
        "ollama": {"endpoint": BASE_URL,
                   "version": read_ollama("/api/version"),
                   "installed_models": read_ollama("/api/tags")},
        "skills": [scan_skills(path, label) for path, label in roots],
        "limits": {"timeout_seconds_per_blocking_http_operation": TIMEOUT_SECONDS,
                   "response_bytes_per_endpoint": MAX_RESPONSE_BYTES,
                   "entries_per_skill_root": MAX_ENTRIES_PER_ROOT,
                   "skill_directory_depth": MAX_DEPTH},
        "note": "Model presence does not prove a model is running, suitable, or profitable. "
                "Skill names do not prove the current assistant can load them. "
                "Review private model/skill names before sharing this output.",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skills-root", action="append", type=Path, default=[],
                        help="Additional local skill directory; may repeat up to 10 times")
    args = parser.parse_args()
    if len(args.skills_root) > MAX_CUSTOM_ROOTS:
        parser.error("At most 10 additional skill roots are allowed")
    print(json.dumps(collect_inventory(args.skills_root), ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
