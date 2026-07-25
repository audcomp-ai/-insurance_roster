"""
Reasoning backend client.

Reads config/model.yaml. Default path is Azure OpenAI in Canada East.
If credentials/endpoint are missing, falls back to mode='offline' so the
deterministic Marcus extractor and QA harness still run.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = REPO_ROOT / "config" / "model.yaml"


def _strip_yaml_comment(line: str) -> str:
    if "#" in line:
        # naive but fine for our simple model.yaml
        in_sq = False
        in_dq = False
        for i, ch in enumerate(line):
            if ch == "'" and not in_dq:
                in_sq = not in_sq
            elif ch == '"' and not in_sq:
                in_dq = not in_dq
            elif ch == "#" and not in_sq and not in_dq:
                return line[:i].rstrip()
    return line.rstrip()


def _parse_simple_yaml(text: str) -> dict[str, Any]:
    """
    Minimal YAML subset parser for model.yaml (no external deps).
    Supports: top-level scalars, one level of nested maps, booleans, null, ints.
    """
    root: dict[str, Any] = {}
    stack: list[tuple[int, dict[str, Any]]] = [(-1, root)]

    for raw in text.splitlines():
        line = _strip_yaml_comment(raw)
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip(" "))
        if ":" not in line:
            continue
        key, _, val = line.lstrip().partition(":")
        key = key.strip()
        val = val.strip()

        while stack and indent <= stack[-1][0]:
            stack.pop()
        parent = stack[-1][1]

        if val == "":
            node: dict[str, Any] = {}
            parent[key] = node
            stack.append((indent, node))
            continue

        # scalar
        if val in ("null", "~", "Null", "NULL"):
            parent[key] = None
        elif val in ("true", "True", "yes", "YES"):
            parent[key] = True
        elif val in ("false", "False", "no", "NO"):
            parent[key] = False
        elif re.fullmatch(r"-?\d+", val):
            parent[key] = int(val)
        elif (val.startswith('"') and val.endswith('"')) or (
            val.startswith("'") and val.endswith("'")
        ):
            parent[key] = val[1:-1]
        else:
            parent[key] = val
    return root


def load_model_config(path: str | Path | None = None) -> dict[str, Any]:
    cfg_path = Path(path) if path else DEFAULT_CONFIG
    if not cfg_path.exists():
        return {
            "active_backend": "offline",
            "residency": "local",
            "offline": {"region": "local", "deployment_type": "n/a"},
        }
    return _parse_simple_yaml(cfg_path.read_text(encoding="utf-8"))


@dataclass
class ReasonerResult:
    text: str
    tokens_used: int | None
    backend: str
    region: str
    raw: dict | None = None


class Reasoner:
    """
    Chat-completions style reasoner.

    env:
      AZURE_OPENAI_API_KEY or FOUNDRY_API_KEY — key for the active CAE backend
      (optional) OPENAI_API_KEY for a plain OpenAI fallback in dev only
    """

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        self.config = config or load_model_config()
        self.active = self.config.get("active_backend") or "offline"
        self.residency = self.config.get("residency") or "unknown"

    @property
    def region(self) -> str:
        block = self.config.get(self.active) or {}
        return str(block.get("region") or self.residency or "unknown")

    @property
    def backend_label(self) -> str:
        return f"{self.active}@{self.region}"

    def complete(
        self,
        *,
        system: str,
        user: str,
        temperature: float = 0.0,
        max_tokens: int = 1200,
    ) -> ReasonerResult:
        if self.active == "azure_openai_cae":
            return self._azure_openai(system, user, temperature, max_tokens)
        if self.active == "claude_useast2":
            block = self.config.get("claude_useast2") or {}
            if not block.get("enabled"):
                raise RuntimeError(
                    "claude_useast2 is not enabled in config/model.yaml "
                    "(compliance gate). Stay on azure_openai_cae or offline."
                )
            return self._azure_openai(
                system, user, temperature, max_tokens, backend_key="claude_useast2"
            )
        # offline: caller should not hit us for extraction; raise clearly
        raise RuntimeError(
            "No live reasoner configured (active_backend="
            f"{self.active}). Use Marcus deterministic mode or set Azure creds."
        )

    def _azure_openai(
        self,
        system: str,
        user: str,
        temperature: float,
        max_tokens: int,
        backend_key: str | None = None,
    ) -> ReasonerResult:
        key = backend_key or self.active
        block = self.config.get(key) or {}
        endpoint = (
            block.get("endpoint")
            or os.environ.get("FOUNDRY_ENDPOINT")
            or os.environ.get("AZURE_OPENAI_ENDPOINT")
        )
        deployment = block.get("deployment") or os.environ.get("OPENAI_DEPLOYMENT")
        api_version = block.get("api_version") or os.environ.get(
            "OPENAI_API_VERSION", "2024-10-21"
        )
        api_key = (
            os.environ.get("AZURE_OPENAI_API_KEY")
            or os.environ.get("FOUNDRY_API_KEY")
            or os.environ.get("OPENAI_API_KEY")
        )

        if not endpoint or not deployment or not api_key:
            raise RuntimeError(
                "Azure reasoner missing endpoint/deployment/api key. "
                "Provision via infra/01_provision_azure.sh and set "
                "AZURE_OPENAI_API_KEY (or run Marcus with --mode deterministic)."
            )

        url = (
            f"{endpoint.rstrip('/')}/openai/deployments/{deployment}/chat/completions"
            f"?api-version={api_version}"
        )
        body = {
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
            "response_format": {"type": "json_object"},
        }
        data = json.dumps(body).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=data,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "api-key": api_key,
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Azure OpenAI HTTP {e.code}: {detail}") from e

        text = raw["choices"][0]["message"]["content"]
        usage = raw.get("usage") or {}
        tokens = usage.get("total_tokens")
        return ReasonerResult(
            text=text,
            tokens_used=tokens,
            backend=key,
            region=str(block.get("region") or "unknown"),
            raw=raw,
        )
