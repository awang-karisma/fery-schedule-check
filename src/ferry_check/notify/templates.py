"""Notification templates: JSON files in the repository (``templates/notify/``).

Rendering rules for every string in a template:

- ``"{{name}}"`` alone keeps the value's type (number, bool, object, list, null).
- ``"text {{name}} text"`` substitutes the value as text (objects as JSON).
- A key whose value is exactly one placeholder that renders empty ("" or null) is dropped,
  so optional fields such as ``url`` disappear instead of being sent blank.
- Unknown placeholders raise TemplateError, so typos fail loudly in the run log.

Secrets (webhook URLs, tokens, headers) never come from templates; the channel adds them.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

PLACEHOLDER = re.compile(r"\{\{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\}\}")
_DROP = object()


class TemplateError(ValueError):
    pass


def _load(path: str) -> dict:
    p = Path(path)
    if not p.is_file():
        raise TemplateError(f"Template not found: {p}")
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise TemplateError(f"Invalid JSON in {p}: {exc}") from exc
    if not isinstance(data, dict):
        raise TemplateError(f"{p} must contain a JSON object")
    return data


def load_template(directory: Path | str, name: str) -> dict:
    return _load(str(Path(directory) / f"{name}.json"))


def _value(name: str, variables: dict[str, Any]) -> Any:
    if name not in variables:
        raise TemplateError(f"Unknown placeholder {{{{{name}}}}}. Available: {', '.join(sorted(variables))}")
    return variables[name]


def _as_text(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (dict, list)):
        return json.dumps(v, ensure_ascii=False)
    return str(v)


def render_text(text: str, variables: dict[str, Any]) -> str:
    return PLACEHOLDER.sub(lambda m: _as_text(_value(m.group(1), variables)), text)


def _render(node: Any, variables: dict[str, Any]) -> Any:
    if isinstance(node, str):
        whole = PLACEHOLDER.fullmatch(node.strip())
        if whole:
            value = _value(whole.group(1), variables)
            return _DROP if value in ("", None) else value
        return render_text(node, variables)
    if isinstance(node, list):
        return [v for v in (_render(x, variables) for x in node) if v is not _DROP]
    if isinstance(node, dict):
        return {k: v for k, v in ((k, _render(x, variables)) for k, x in node.items()) if v is not _DROP}
    return node


def render(node: Any, variables: dict[str, Any]) -> Any:
    """Render a template node (dict/list/str/...) with ``variables``."""
    result = _render(node, variables)
    return None if result is _DROP else result
