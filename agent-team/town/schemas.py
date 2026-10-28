"""JSON shapes each agent must answer in (passed to Claude Code with --json-schema).

Fixed answer shapes are what let the orchestrator act on an agent's work without guessing.
"""
from __future__ import annotations

from pathlib import Path

from . import config as C

_str = {"type": "string"}
_strs = {"type": "array", "items": _str}

TASK = {
    "type": "object",
    "properties": {
        "id": _str, "title": _str,
        "role": {"type": "string", "enum": C.WORKER_ROLES},
        "description": _str, "acceptance": _strs, "depends_on": _strs, "paths": _strs,
    },
    "required": ["id", "title", "role", "description", "acceptance", "depends_on"],
}

PLAN = {
    "type": "object",
    "properties": {
        "summary": _str,
        "features": {"type": "array", "items": {"type": "object", "properties": {
            "id": _str, "name": _str, "acceptance": _strs}, "required": ["id", "name"]}},
        "tasks": {"type": "array", "items": TASK},
        "open_questions": _strs,
    },
    "required": ["summary", "tasks"],
}

DESIGN = {
    "type": "object",
    "properties": {"summary": _str, "decisions": _strs, "tasks": {"type": "array", "items": TASK}},
    "required": ["summary", "tasks"],
}

WORK = {
    "type": "object",
    "properties": {
        "status": {"type": "string", "enum": ["done", "blocked"]},
        "summary": _str, "files_changed": _strs, "tests": _str, "notes": _str,
    },
    "required": ["status", "summary"],
}

MERGE = {
    "type": "object",
    "properties": {"resolved": {"type": "boolean"}, "summary": _str},
    "required": ["resolved", "summary"],
}

QA = {
    "type": "object",
    "properties": {
        "tests_total": {"type": "integer"}, "tests_passed": {"type": "integer"},
        "build_ok": {"type": "boolean"}, "app_started": {"type": "boolean"},
        "criteria_total": {"type": "integer"}, "criteria_passed": {"type": "integer"},
        "issues": {"type": "array", "items": {"type": "object", "properties": {
            "title": _str, "role": {"type": "string", "enum": C.WORKER_ROLES},
            "severity": {"type": "string", "enum": ["critical", "high", "medium", "low"]},
            "details": _str}, "required": ["title", "role", "severity", "details"]}},
        "summary": _str,
    },
    "required": ["tests_total", "tests_passed", "build_ok", "issues", "summary"],
}


REVIEW = {
    "type": "object",
    "properties": {
        "findings": {"type": "array", "items": {"type": "object", "properties": {
            "title": _str, "role": {"type": "string", "enum": C.WORKER_ROLES},
            "severity": {"type": "string", "enum": ["critical", "high", "medium", "low"]},
            "files": _strs, "details": _str}, "required": ["title", "role", "severity", "details"]}},
        "summary": _str,
    },
    "required": ["findings", "summary"],
}


def render(name: str, **values) -> str:
    """Fill a prompt template from prompts/<name>.md. Unknown {placeholders} are left alone."""
    text = (C.PROMPTS / f"{name}.md").read_text(encoding="utf-8")
    for k, v in values.items():
        if isinstance(v, (list, tuple)):
            v = "\n".join(f"- {x}" for x in v) if v else "- (none)"
        text = text.replace("{" + k + "}", str(v))
    return text


def read_text(p: Path, default: str = "") -> str:
    try:
        return p.read_text(encoding="utf-8")
    except OSError:
        return default
