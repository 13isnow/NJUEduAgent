"""Narrow client for the RAGFlow v1.0.0 retrieval endpoint."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .config import CourseRelease, Document, RagSettings

LIMIT = 5
MIN_SCORE = 0.2


class RetrievalError(RuntimeError):
    """A transport, authorization or protocol failure, not an empty result."""


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None  # Never forward the bearer token to a redirect destination.


@dataclass(frozen=True)
class Evidence:
    document: Document
    chunk_id: str
    excerpt: str
    score: float
    pages: tuple[int, ...]


def _pages(positions, base: int | None) -> tuple[int, ...]:
    if base is None or not isinstance(positions, list):
        return ()
    pages = set()
    for box in positions:
        if (not isinstance(box, list) or len(box) != 5 or
                type(box[0]) is not int or box[0] < base):
            return ()
        pages.add(box[0] - base + 1)
    return tuple(sorted(pages))


class RagFlowClient:
    def __init__(self, settings: RagSettings):
        self.settings = settings
        self.opener = build_opener(_NoRedirect())

    def retrieve(self, question: str, release: CourseRelease) -> tuple[Evidence, ...]:
        allowed = {doc.document_id: doc for doc in release.documents}
        if not allowed or not release.dataset_id or not question.strip():
            raise RetrievalError("检索范围或问题为空")
        body = {"question": question.strip(), "dataset_ids": [release.dataset_id],
                "document_ids": list(allowed), "page": 1, "page_size": LIMIT,
                "similarity_threshold": MIN_SCORE, "include_knowledge_compilation": False}
        request = Request(self.settings.base_url + "/api/v1/retrieval",
                          data=json.dumps(body).encode(), headers={
                              "Authorization": f"Bearer {self.settings.api_key}",
                              "Content-Type": "application/json", "Accept": "application/json"})
        try:
            with self.opener.open(request, timeout=self.settings.timeout) as response:
                if response.status != 200:
                    raise RetrievalError(f"HTTP {response.status}")
                payload = json.load(response)
        except HTTPError as exc:
            exc.close()
            raise RetrievalError(f"HTTP {exc.code}") from exc
        except (URLError, OSError, HTTPException, ValueError) as exc:
            raise RetrievalError("连接失败或响应无效") from exc
        if not isinstance(payload, dict) or type(payload.get("code")) is not int:
            raise RetrievalError("无效的 RAGFlow 响应")
        if payload["code"] != 0:
            raise RetrievalError(f"RAGFlow 业务错误 {payload['code']}")
        data = payload.get("data")
        if not isinstance(data, dict) or not isinstance(data.get("chunks"), list):
            raise RetrievalError("RAGFlow 未返回片段列表")
        hits = []
        seen = set()
        for row in data["chunks"]:
            if not isinstance(row, dict):
                raise RetrievalError("RAGFlow 片段格式无效")
            doc_id = row.get("document_id")
            if row.get("dataset_id") != release.dataset_id or not isinstance(doc_id, str) or doc_id not in allowed:
                raise RetrievalError("返回的片段不在发布清单内")
            chunk, content, score = row.get("id"), row.get("content"), row.get("similarity")
            if (not isinstance(chunk, str) or not chunk.strip() or not isinstance(content, str)
                    or type(score) not in (float, int) or not math.isfinite(score)):
                raise RetrievalError("RAGFlow 片段字段无效")
            identity = (doc_id, chunk)
            if identity in seen or not content.strip() or score < MIN_SCORE:
                continue
            seen.add(identity)
            doc = allowed[doc_id]
            hits.append(Evidence(doc, chunk, content.strip()[:2400], score, _pages(row.get("positions"), doc.page_base)))
        return tuple(hits[:LIMIT])
