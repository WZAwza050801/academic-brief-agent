"""结构化日志与 run ID（Epic A5，设计文档 §17.1）。

每次流水线运行分配 run_id；所有日志带 run_id，可回放定位。
"""

from __future__ import annotations

import logging
import sys
import uuid
from contextlib import contextmanager

import structlog


def configure_logging(level: int = logging.INFO, json_output: bool = False) -> None:
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.dev.ConsoleRenderer()
            if not json_output
            else structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(level),
        logger_factory=structlog.PrintLoggerFactory(file=sys.stderr),
        cache_logger_on_first_use=True,
    )


def new_run_id() -> str:
    return str(uuid.uuid4())


@contextmanager
def run_context(run_id: str | None = None):
    """绑定 run_id 到上下文；范围内所有日志自动携带。"""
    rid = run_id or new_run_id()
    structlog.contextvars.bind_contextvars(run_id=rid)
    log = structlog.get_logger("run")
    log.info("run.start")
    try:
        yield rid
    except Exception:
        log.error("run.failed")
        raise
    else:
        log.info("run.end")
