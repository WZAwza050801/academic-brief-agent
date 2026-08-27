"""GitHub 社区信号适配器（Epic F2，设计文档 §9.1）。

按论文标题搜代码仓库 → 启发式匹配置信度 → 观测（不猜）：
- 匹配必须命中仓库名或描述中的标题关键词，否则 confidence=None 不落信号；
- 观测记录 star/fork/open_issues + 仓库年龄与最近推送（raw_value 全量保存）；
- 速度（stars/天）由 scoring 层从多次观测计算，本层只做诚实观测。

限流：认证 5000/hr；未配 token 仍可匿名（60/hr，仅演示用）。
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime

from .base import AdapterError, HttpTransport

GITHUB_API = "https://api.github.com"
PARSER_VERSION = "github-repos.v1"

_STOPWORDS = {
    "a",
    "an",
    "the",
    "for",
    "with",
    "and",
    "of",
    "in",
    "on",
    "to",
    "from",
    "by",
    "deep",
    "learning",  # 泛词不进搜索（降低误匹配）
}


def _significant_tokens(title: str, limit: int = 3) -> list[str]:
    words = re.findall(r"[A-Za-z][A-Za-z0-9\-]{2,}", title)
    tokens = []
    for w in words:
        if (
            w.lower() not in _STOPWORDS
            and not w.islower()
            and w.lower() not in ("deep", "learning")
        ):
            tokens.append(w)  # 保留大小写敏感的专名（如 Splam、SpliceAI）
        if len(tokens) >= limit:
            break
    # 专名不够时回退到前几个非停用词
    if not tokens:
        tokens = [w for w in words if w.lower() not in _STOPWORDS][:limit]
    return tokens


@dataclass(frozen=True)
class GithubObservation:
    repo_full_name: str
    html_url: str
    stars: int
    forks: int
    open_issues: int
    created_at: str
    pushed_at: str
    description: str | None
    confidence: str  # high | medium | low
    matched_terms: list[str]

    def to_community_payload(self, observed_at: datetime) -> dict:
        """§9.3 字段：source/observed_at/window_hours/raw_value/normalized_value/
        evidence_url/confidence。window_hours=自仓库创建以来的观测窗。"""
        age_hours = max(
            (observed_at - datetime.fromisoformat(self.created_at)).total_seconds() / 3600,
            1.0,
        )
        return {
            "source": "github",
            "external_id": self.repo_full_name,
            "observed_at": observed_at.isoformat(),
            "window_hours": round(age_hours, 2),
            "raw_value": {
                "stars": self.stars,
                "forks": self.forks,
                "open_issues": self.open_issues,
                "created_at": self.created_at,
                "pushed_at": self.pushed_at,
                "description": self.description,
                "matched_terms": self.matched_terms,
                "parser_version": PARSER_VERSION,
            },
            "evidence_url": self.html_url,
            "confidence": self.confidence,
        }


def parse_search_response(doc: dict, title: str) -> GithubObservation | None:
    """确定性匹配启发式：纯函数（夹具单测对象）。"""
    items = doc.get("items") or []
    if not items:
        return None
    tokens = [t.lower() for t in _significant_tokens(title)]
    if not tokens:
        return None

    best: tuple[int, GithubObservation] | None = None
    for repo in items[:5]:
        name = (repo.get("name") or "").lower()
        desc = (repo.get("description") or "").lower()
        matched = [t for t in tokens if t in name or t in desc]
        if not matched:
            continue
        in_name = any(t in name for t in tokens)
        score = len(matched) + (1 if in_name else 0)
        obs = GithubObservation(
            repo_full_name=repo["full_name"],
            html_url=repo["html_url"],
            stars=repo.get("stargazers_count", 0),
            forks=repo.get("forks_count", 0),
            open_issues=repo.get("open_issues_count", 0),
            created_at=repo.get("created_at") or "",
            pushed_at=repo.get("pushed_at") or "",
            description=repo.get("description"),
            # 仓库名命中标题专名 → high（论文工具同名是最强匹配信号）
            confidence="high" if in_name else "medium",
            matched_terms=matched,
        )
        if best is None or score > best[0]:
            best = (score, obs)
    if best is None:
        return None
    return best[1]


class GithubSignalAdapter:
    source_id = "github"
    parser_version = PARSER_VERSION

    def __init__(self, transport: HttpTransport):
        self._transport = transport

    def observe_for_title(
        self, title: str, observed_at: datetime | None = None
    ) -> GithubObservation | None:
        tokens = _significant_tokens(title)
        if not tokens:
            return None
        observed_at = observed_at or datetime.now(UTC)
        query = f"{' '.join(tokens)} in:name,description"
        resp = self._transport.get(
            f"{GITHUB_API}/search/repositories", {"q": query, "per_page": "5"}
        )
        if resp.status == 404:
            return None
        if not resp.ok:
            raise AdapterError(f"github search HTTP {resp.status}")
        try:
            doc = json.loads(resp.text)
        except json.JSONDecodeError as exc:
            raise AdapterError(f"github search JSON error: {exc}") from exc
        return parse_search_response(doc, title)
