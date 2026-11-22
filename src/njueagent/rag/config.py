"""Local RAG configuration and teacher-owned publication manifests."""

from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit


class RagConfigError(ValueError):
    """Configuration is incomplete; never fall back to a wider search."""


def rag_enabled() -> bool:
    return os.getenv("RAG_ENABLED", "false").strip().lower() == "true"


def _required(obj: dict, key: str) -> str:
    value = obj.get(key)
    if not isinstance(value, str) or not value.strip():
        raise RagConfigError(f"发布清单缺少有效的 {key}")
    return value.strip()


@dataclass(frozen=True)
class Document:
    document_id: str
    title: str
    source: str
    # A reviewer must verify the parser's page numbering before enabling it.
    page_base: int | None = None


@dataclass(frozen=True)
class CourseRelease:
    course_id: str
    release_id: str
    dataset_id: str
    documents: tuple[Document, ...]

    @classmethod
    def load(cls, path: Path) -> CourseRelease:
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise RagConfigError("课程发布清单不可读或不是有效 JSON") from exc
        if not isinstance(raw, dict):
            raise RagConfigError("课程发布清单必须是对象")
        items = raw.get("documents")
        if not isinstance(items, list) or not items:
            raise RagConfigError("课程尚未发布任何文档")
        documents = []
        seen = set()
        for item in items:
            if not isinstance(item, dict):
                raise RagConfigError("无效的文档记录")
            doc_id = _required(item, "document_id")
            if doc_id in seen:
                raise RagConfigError("发布清单有重复的 document_id")
            seen.add(doc_id)
            base = item.get("page_base")
            if base is not None and (type(base) is not int or base not in (0, 1)):
                raise RagConfigError("page_base 必须是 0、1 或 null")
            documents.append(Document(doc_id, _required(item, "title"), _required(item, "source"), base))
        return cls(_required(raw, "course_id"), _required(raw, "release_id"),
                   _required(raw, "dataset_id"), tuple(documents))


@dataclass(frozen=True)
class RagSettings:
    base_url: str
    api_key: str = field(repr=False)
    timeout: float
    release: CourseRelease

    @classmethod
    def load(cls, workspace: Path) -> RagSettings:
        if not rag_enabled():
            raise RagConfigError("课程 RAG 未启用（RAG_ENABLED=false）")
        url = os.getenv("RAGFLOW_BASE_URL", "").strip().rstrip("/")
        try:
            parts = urlsplit(url)
            valid = (parts.scheme in {"http", "https"} and parts.hostname and
                     parts.username is None and not parts.query and not parts.fragment)
            _ = parts.port
        except ValueError:
            valid = False
        if not valid:
            raise RagConfigError("RAGFLOW_BASE_URL 需要不含凭据的 HTTP(S) 服务地址")
        key = os.getenv("RAGFLOW_API_KEY", "").strip()
        if not key or not key.isascii() or not key.isprintable():
            raise RagConfigError("请配置有效的 RAGFLOW_API_KEY")
        try:
            timeout = float(os.getenv("RAG_TIMEOUT_SECONDS", "10"))
            if not math.isfinite(timeout) or timeout <= 0:
                raise ValueError
        except ValueError as exc:
            raise RagConfigError("RAG_TIMEOUT_SECONDS 必须是正数") from exc
        manifest = os.getenv("RAG_COURSE_RELEASE", "").strip()
        if not manifest:
            raise RagConfigError("请配置 RAG_COURSE_RELEASE")
        return cls(url, key, timeout, CourseRelease.load(workspace / manifest))
