"""One JSON object per line, with secrets and personal data masked (PRD 19)."""

import json
import logging
import re
import sys
from contextvars import ContextVar
from datetime import UTC, datetime

FIELDS = ("request_id", "run_id", "unit", "rule_id", "duration_ms", "error_code")
context: ContextVar[dict | None] = ContextVar("log_context", default=None)

MASKS = [
    (re.compile(r"(?i)\b(password|passwd|pwd|secret|token|api[_-]?key|authorization)(\"?\s*[=:]\s*\"?)(bearer\s+)?[^\s\"',;&]+"), r"\1\2[hidden]"),  # noqa: E501
    (re.compile(r"\b(sk-ant-|ghp_|gho_|ghs_|github_pat_)[\w-]+"), "[token]"),
    (re.compile(r"(?i)\bbearer\s+[\w.~+/-]+=*"), "Bearer [token]"),
    (re.compile(r"://[^/\s:@]+:[^/\s@]+@"), "://[hidden]@"),
    (re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+"), "[email]"),
    (re.compile(r"(?<![\w.-])(?!\d{4}-\d\d-\d\d\b)\+?\d[\d ()-]{8,}\d(?![\w.-])"), "[phone]"),
]  # fmt: skip


def mask(text: str) -> str:
    for pattern, replacement in MASKS:
        text = pattern.sub(replacement, text)
    return text


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        line = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname.lower(),
            "event": mask(record.getMessage()),
        }
        known = (context.get() or {}) | {f: getattr(record, f) for f in FIELDS if hasattr(record, f)}
        line |= {f: v if isinstance(v, int) else str(v) for f, v in known.items() if v is not None}
        if record.exc_info:
            line["error"] = mask(self.formatException(record.exc_info))
        return json.dumps(line, ensure_ascii=False)


def set_up() -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)
    for noisy in ("httpx", "httpx2", "anthropic", "uvicorn.access"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
