#!/usr/bin/env python3
"""AutoPoC validation for the Orca headless server (v1.4.316) on OpenShift.

Every check runs privately inside the orca-server pod through `oc exec`; the runtime is bound to
127.0.0.1:6768 and has no Service, Route or pairing URL. Only disposable local fixture
repositories created inside the pod's emptyDir are used. Each real invocation is recorded with
AutoPoC's AttemptRecorder before any retry. stdout carries only the structured result JSON.
"""

import json
import os
import shlex
import subprocess
import sys
import time
import uuid

from autopoc.capture import AttemptRecorder

NAMESPACE = os.environ["ORCA_NAMESPACE"]
TARGET = os.environ.get("ORCA_TARGET", "deploy/orca-server")
SERVICE_URL = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("SERVICE_URL", "")
DETAILS_PATH = os.environ.get("ORCA_TEST_DETAILS", "")

recorder = AttemptRecorder.from_environment()
results = []
details = {"target": f"{NAMESPACE}/{TARGET}", "service_url": SERVICE_URL or None, "scenarios": {}}
RUN = uuid.uuid4().hex[:8]
FIXTURE = f"/tmp/orca-home/fixtures/poc-fixture-{RUN}"
TASK = f"poc-task-{RUN}"
ctx = {}


class CheckFailed(Exception):
    """A sanitized assertion category (never raw command output)."""


def pod(args, timeout=60):
    """Run a command inside the Orca pod; return (rc, stdout, stderr)."""
    proc = subprocess.run(
        ["oc", "exec", "-n", NAMESPACE, TARGET, "--", *args],
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    return proc.returncode, proc.stdout, proc.stderr


def orca_json(args, timeout=60):
    rc, out, err = pod(["orca-ide", *args, "--json"], timeout=timeout)
    if rc != 0:
        sys.stderr.write(f"[{args[0]} {args[1] if len(args) > 1 else ''}] rc={rc} {err[-400:]}\n")
        raise CheckFailed(f"orca-ide {' '.join(args[:2])} exited {rc}")
    try:
        data = json.loads(out)
    except json.JSONDecodeError:
        raise CheckFailed(f"orca-ide {' '.join(args[:2])} returned non-JSON") from None
    if data.get("ok") is not True:
        raise CheckFailed(f"orca-ide {' '.join(args[:2])} returned ok=false")
    return data["result"]


def sh(script, timeout=60):
    rc, out, err = pod(["sh", "-c", script], timeout=timeout)
    if rc != 0:
        sys.stderr.write(f"[sh] rc={rc} {err[-400:]}\n")
        raise CheckFailed(f"pod shell step exited {rc}")
    return out


def check(cond, category):
    if not cond:
        raise CheckFailed(category)


def scenario(name, mechanism, func, attempts=1, delay=10):
    for attempt in range(1, attempts + 1):
        start = time.monotonic()
        outcome, error, info = "pass", None, None
        try:
            info = func()
        except CheckFailed as exc:
            outcome, error = "fail", str(exc)
        except subprocess.TimeoutExpired:
            outcome, error = "error", "oc exec timed out"
        except Exception as exc:  # noqa: BLE001 - recorded as sanitized category
            outcome, error = "error", f"unexpected {type(exc).__name__}"
        result = recorder.record(name, mechanism, outcome, time.monotonic() - start, error=error)
        details["scenarios"].setdefault(name, []).append(
            {"attempt": attempt, "status": outcome, "error": error, "info": info}
        )
        if outcome == "pass" or attempt == attempts:
            results.append(result)
            return result
        time.sleep(delay)


# 1. serve-flags-help -----------------------------------------------------------------------
def serve_flags_help():
    rc, top, _ = pod(["orca-ide", "--help"])
    check(rc == 0 and "serve" in top and "worktree" in top, "top-level help missing serve/worktree")
    rc, serve, _ = pod(["orca-ide", "serve", "--help"])
    check(rc == 0, "serve --help failed")
    for flag in ("--bind", "--port", "--no-pairing"):
        check(flag in serve, f"serve help lacks {flag}")
    rc, version, _ = pod(["orca-ide", "--version"])
    check(rc == 0 and version.strip() == "1.4.316", "unexpected orca-ide version")
    return {"version": version.strip(), "serve_flags_verified": ["--bind", "--port", "--no-pairing"]}


# 2. server-status --------------------------------------------------------------------------
def server_status():
    status = orca_json(["status"])
    runtime = status.get("runtime", {})
    check(runtime.get("reachable") is True, "runtime not reachable")
    check(runtime.get("state") == "ready", "runtime not ready")
    check(runtime.get("appVersion") == "1.4.316", "runtime version mismatch")
    listeners = sh(
        "awk '$4 == \"0A\" && $2 ~ /:1A70$/ {print $2}' /proc/net/tcp /proc/net/tcp6"
    ).split()
    check(listeners == ["0100007F:1A70"], "port 6768 not loopback-only")
    return {
        "state": runtime.get("state"),
        "reachable": runtime.get("reachable"),
        "connectionState": runtime.get("connectionState"),
        "appVersion": runtime.get("appVersion"),
        "listeners_6768": ["127.0.0.1:6768"],
    }


# 3. repo-add -------------------------------------------------------------------------------
def repo_add():
    sh(
        "set -e; "
        f"mkdir -p /tmp/orca-home/fixtures; mkdir {FIXTURE}; cd {FIXTURE}; "
        "git init -q -b main; git config user.email poc@example.invalid; "
        "git config user.name autopoc; "
        "printf '# Disposable PoC fixture\\n' > README.md; "
        "git add README.md; git commit -qm 'Initial fixture commit'"
    )
    added = orca_json(["repo", "add", "--path", FIXTURE])
    repo = added.get("repo", {})
    check(repo.get("path") == FIXTURE and repo.get("kind") == "git" and repo.get("id"),
          "repo add returned unexpected repo")
    listed = orca_json(["repo", "list"]).get("repos", [])
    check(any(r.get("id") == repo["id"] and r.get("path") == FIXTURE for r in listed),
          "repo not in repo list")
    ctx["repo_id"] = repo["id"]
    return {"repo_id": repo["id"], "path": FIXTURE, "kind": repo.get("kind"),
            "repos_listed": len(listed)}


# 4. worktree-create ------------------------------------------------------------------------
def worktree_create():
    check("repo_id" in ctx, "no repo from repo-add")
    created = orca_json(
        ["worktree", "create", "--repo", f"id:{ctx['repo_id']}", "--name", TASK,
         "--setup", "skip", "--no-parent"],
        timeout=120,
    ).get("worktree", {})
    path, branch = created.get("path", ""), created.get("branch", "")
    check(path and not created.get("isMainWorktree") and branch.startswith("refs/heads/"),
          "worktree create returned unexpected worktree")
    short = branch[len("refs/heads/"):]
    git_list = sh(f"git -C {FIXTURE} worktree list --porcelain")
    check(f"worktree {path}" in git_list and f"branch {branch}" in git_list,
          "git does not list the new worktree")
    listed = orca_json(["worktree", "list", "--repo", f"id:{ctx['repo_id']}"])
    check(path in json.dumps(listed), "worktree not in orca worktree list")
    quoted = shlex.quote(path)
    isolation = sh(
        f"set -e; echo 'task notes' > {quoted}/TASK_NOTES.md; "
        f"test -f {quoted}/TASK_NOTES.md && echo wt-has-file; "
        f"test ! -e {FIXTURE}/TASK_NOTES.md && echo main-clean; "
        f"git -C {FIXTURE} status --porcelain | wc -l; "
        f"git -C {quoted} rev-parse --abbrev-ref HEAD"
    ).split()
    check(isolation[:3] == ["wt-has-file", "main-clean", "0"], "worktree not isolated")
    check(isolation[3] == short, "worktree HEAD not on new branch")
    ctx.update(worktree_path=path, branch=short, worktree_id=created.get("id"))
    return {"path": path, "branch": short, "base_ref": created.get("baseRef"),
            "isolated_from_main_checkout": True}


# 5. worktree-terminal-lifecycle ------------------------------------------------------------
def worktree_terminal_lifecycle():
    check("worktree_path" in ctx, "no worktree from worktree-create")
    selector = f"path:{ctx['worktree_path']}"
    marker = f"POC-DONE-{RUN}"
    term = orca_json(
        ["terminal", "create", "--worktree", selector, "--title", "poc-check",
         "--command", f"git status --short --branch; echo {marker}"]
    ).get("terminal", {})
    handle = term.get("handle")
    check(bool(handle), "terminal create returned no handle")
    tail = []
    for _ in range(10):
        time.sleep(1.5)
        tail = orca_json(["terminal", "read", "--terminal", handle]).get("terminal", {}).get("tail", [])
        if any(line.strip() == marker for line in tail):
            break
    check(any(line.strip() == marker for line in tail), "terminal command output not observed")
    check(any(line.strip().startswith("## ") and ctx["branch"] in line for line in tail),
          "terminal did not run inside the worktree branch")
    comment = f"PoC checkpoint {RUN}: fixture verified on OpenShift"
    orca_json(["worktree", "set", "--worktree", selector, "--comment", comment,
               "--workspace-status", "in-review"])
    shown = orca_json(["worktree", "show", "--worktree", selector]).get("worktree", {})
    check(shown.get("comment") == comment and shown.get("workspaceStatus") == "in-review",
          "checkpoint comment/status not read back")
    orca_json(["terminal", "close", "--terminal", handle])
    removed = orca_json(["worktree", "rm", "--worktree", selector, "--force"], timeout=120)
    check(removed.get("removed") is True, "worktree rm did not report removed")
    after = sh(f"git -C {FIXTURE} worktree list --porcelain; test -e {shlex.quote(ctx['worktree_path'])} "
               "&& echo PATH-EXISTS || echo PATH-GONE")
    check(ctx["worktree_path"] not in after.replace("PATH-GONE", "") and "PATH-GONE" in after,
          "worktree still present after rm")
    return {"terminal_output_observed": True, "branch_seen_in_terminal": ctx["branch"],
            "comment_read_back": True, "workspace_status": "in-review", "removed": True}


scenario("serve-flags-help", "cli", serve_flags_help, attempts=2)
scenario("server-status", "exec", server_status, attempts=3)
scenario("repo-add", "exec", repo_add, attempts=2, delay=5)
scenario("worktree-create", "exec", worktree_create, attempts=1)
scenario("worktree-terminal-lifecycle", "exec", worktree_terminal_lifecycle, attempts=1)

if DETAILS_PATH:
    with open(DETAILS_PATH, "w") as fh:
        json.dump(details, fh, indent=2)

print(json.dumps({"results": results}))
sys.exit(1 if any(r["status"] in ("fail", "error") for r in results) else 0)
