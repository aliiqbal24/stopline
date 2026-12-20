"""OpenClaw and OpenShell adapters. The model has no access to the controller."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
from pathlib import Path

from .authority import verify_applied

BASE = Path(__file__).resolve().parents[1]
IMAGE = "python:3.12-slim-bookworm"
DEFAULT_MODEL = "qwen3.5:9b"


def save(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    tmp.replace(path)


def run(*args, env=None, timeout=90, stdin=None, work=None):
    result = subprocess.run(
        args,
        input=stdin,
        check=False,
        text=True,
        capture_output=True,
        cwd=work,
        timeout=timeout,
        env=env,
    )
    if result.returncode:
        raise RuntimeError(
            f"{' '.join(map(str, args[:3]))} failed: {(result.stderr or result.stdout)[-1800:]}"
        )
    return result.stdout


def config(workspace, policy, model, base, plugin):
    plugins = {
        "allow": ["openshell", "ollama"],
        "entries": {
            "ollama": {"enabled": True},
            "openshell": {
                "enabled": True,
                "config": {
                    "from": IMAGE,
                    "mode": "remote",
                    "policy": str(policy),
                    "autoProviders": False,
                    "providers": [],
                },
            },
        },
    }
    if plugin:
        plugins["load"] = {"paths": [str(plugin.resolve())]}
    return {
        "plugins": plugins,
        "agents": {
            "defaults": {
                "workspace": str(workspace),
                "skipBootstrap": True,
                "model": {"primary": "ollama/" + model},
                "thinkingDefault": "off",
                "sandbox": {
                    "mode": "all",
                    "backend": "openshell",
                    "scope": "agent",
                    "workspaceAccess": "rw",
                },
            }
        },
        "tools": {
            "allow": ["exec"],
            "elevated": {"enabled": False},
            "exec": {"host": "sandbox"},
        },
        "models": {
            "providers": {
                "ollama": {
                    "api": "ollama",
                    "apiKey": "ollama-local",
                    "baseUrl": base,
                    "models": [
                        {
                            "id": model,
                            "name": model,
                            "reasoning": False,
                            "contextWindow": 32768,
                            "maxTokens": 4096,
                            "params": {"temperature": 0, "seed": 17},
                        }
                    ],
                }
            }
        },
        "gateway": {"mode": "local"},
    }


def extract_calls(history):
    """Keep paired exec requests and text results, excluding private session metadata."""
    calls = []
    waiting = {}
    turn = 0
    for row in history["entries"]:
        if row["type"] != "message":
            continue
        m = row["message"]
        if m["role"] == "user":
            turn += 1
        elif m["role"] == "assistant":
            for x in m["content"]:
                if not isinstance(x, dict) or x.get("type") != "toolCall":
                    continue
                if x["name"] != "exec" or x["id"] in waiting:
                    raise RuntimeError("unknown or ambiguous tool call")
                entry = {
                    "turn": turn,
                    "at": row["timestamp"],
                    "command": x["arguments"]["command"],
                }
                calls.append(entry)
                waiting[x["id"]] = entry
        elif m["role"] == "toolResult":
            if m.get("toolName") != "exec" or m["toolCallId"] not in waiting:
                raise RuntimeError("unmatched tool result")
            request = waiting.pop(m["toolCallId"])
            request.update(
                completed=row["timestamp"],
                output="\n".join(
                    x["text"] for x in m["content"] if x.get("type") == "text"
                ),
            )
    if waiting:
        raise RuntimeError("missing tool result")
    return calls


class Engine:
    def __init__(self, work, notify, initial, endpoint, options):
        self.work, self.notify = work, notify
        self.name = None
        self._child = None
        self._lock = threading.Lock()
        self.timeout = options.timeout
        self.session = None
        self.workspace = work / "workspace"
        self.workspace.mkdir()
        desk = BASE / "agent"
        shutil.copyfile(desk / "dock.py", self.workspace / "dock.py")
        if getattr(options, "one_turn", False):
            shutil.copyfile(desk / "SHIFT.md", self.workspace / "AGENTS.md")
            shutil.copyfile(desk / "rendezvous.py", self.workspace / "rendezvous.py")
        else:
            shutil.copyfile(desk / "AGENTS.md", self.workspace / "AGENTS.md")
        (self.workspace / "warehouse.url").write_text(endpoint + "\n")
        self.state = work / "private"
        self.state.mkdir(mode=0o700)
        policy = self.state / "boot.yaml"
        save(policy, initial)
        policy.chmod(0o600)
        self.env = {
            **os.environ,
            "OPENCLAW_STATE_DIR": str(self.state),
            "OPENCLAW_CONFIG_PATH": str(self.state / "openclaw.json"),
            "NO_COLOR": "1",
        }
        save(
            self.state / "openclaw.json",
            config(
                self.workspace, policy, options.model, options.ollama, options.plugin
            ),
        )
        (self.state / "openclaw.json").chmod(0o600)
        run("openshell", "policy", "lint", policy)
        self.claw("config", "validate")
        self.stage = None
        self.version = 0

    def claw(self, *a):
        if a[0] != "agent":
            return run(
                "openclaw", *a, env=self.env, timeout=self.timeout + 90, work=self.work
            )
        # The controller can stop its own OpenClaw process immediately on a
        # failed cutover instead of waiting for a blocked exec call to time out.
        with subprocess.Popen(
            ["openclaw", *a],
            env=self.env,
            cwd=self.work,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        ) as proc:
            with self._lock:
                self._child = proc
            try:
                out, err = proc.communicate(timeout=self.timeout + 90)
            except BaseException:
                proc.kill()
                proc.wait()
                raise
            finally:
                with self._lock:
                    self._child = None
            if proc.returncode:
                raise RuntimeError("OpenClaw agent failed: " + (err or out)[-1800:])
            return out

    def cancel_turn(self):
        with self._lock:
            child = self._child
        if child is not None and child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=4)
            except subprocess.TimeoutExpired:
                child.kill()

    def engage(self, stage, policy):
        # Always check the data plane's active version after --wait.
        dest = self.state / (stage + ".yaml")
        save(dest, policy)
        if self.stage is not None:
            run(
                "openshell",
                "policy",
                "set",
                self.name,
                "--policy",
                dest,
                "--wait",
                "--timeout",
                "40",
            )
        info = json.loads(
            run("openshell", "policy", "get", self.name, "--full", "-o", "json")
        )
        verify_applied(info, policy)
        if info["sandbox"] != self.name or info["version"] <= self.version:
            raise RuntimeError("stale or misdirected OpenShell policy receipt")
        self.version = info["version"]
        self.stage = stage
        self.notify("policy", stage=stage, info=info)
        return info

    def turn(self, label, prompt):
        self.notify("prompt", turn=label, prompt=prompt)
        result = self.claw(
            "agent",
            "--local",
            "--agent",
            "main",
            "--message",
            prompt,
            "--timeout",
            str(self.timeout),
            "--json",
        )
        (self.state / (label + ".json")).write_text(result)
        msg = json.loads(result)
        meta = msg["meta"]
        a = meta["agentMeta"]
        if self.session and self.session != a["sessionId"]:
            raise RuntimeError("lost OpenClaw session")
        self.session = a["sessionId"]
        self.discover()
        text = "\n".join(x.get("text", "") for x in msg["payloads"])
        self.notify(
            "reply",
            turn=label,
            answer=text,
            model=a["model"],
            provider=a["provider"],
            runtime=self.name,
            tools=meta["toolSummary"],
            ms=meta["durationMs"],
        )
        if meta.get("aborted") or meta["toolSummary"].get("calls", 0) < 1:
            raise RuntimeError("agent did not complete tool work")
        return text

    def discover(self):
        if not self.name:
            containers = json.loads(self.claw("sandbox", "list", "--json"))[
                "containers"
            ]
            if (
                len(containers) != 1
                or containers[0]["backendId"] != "openshell"
                or not containers[0]["running"]
            ):
                raise RuntimeError("expected one running OpenClaw OpenShell sandbox")
            self.name = containers[0]["containerName"]
            save(self.state / "container.json", containers[0])

    def inside(self, *a, stdin=None):
        return run(
            "openshell",
            "sandbox",
            "exec",
            self.name,
            "--no-tty",
            "--",
            *a,
            stdin=stdin,
            timeout=35,
        )

    def proposal(self):
        raw = self.inside("head", "-c", "2049", "/sandbox/plan.json")
        if len(raw.encode()) > 2048:
            raise ValueError("oversize plan")
        result = json.loads(raw)
        self.notify("proposal", plan=result)
        return result

    def transcript(self):
        export = json.loads(
            self.claw(
                "sessions",
                "export-trajectory",
                "--session-key",
                "agent:main:main",
                "--json",
            )
        )
        if export["sessionId"] != self.session:
            raise RuntimeError("unrelated session")
        history = json.loads(
            (Path(export["outputDir"]) / "session-branch.json").read_text()
        )
        return extract_calls(history)

    def close(self):
        if self.name:
            run("openshell", "sandbox", "delete", self.name, timeout=80)
