"""专题包加载与确定性预筛（Epic C/F1，设计文档 §10.1 第一阶段）。

规则：能由词表、期刊表与数据库完成的不交给 Agent 猜（§3.1 确定性优先）。
预筛只回答"这篇是否可能属于该专题"；语义评分留给第二阶段（相关性 Agent）。

评分（全部可解释，逐命中留痕）：
    score = positive_hits × 1.0 + venue_bonus − negative_hits × 2.0
    venue_bonus = 0.5（venue 命中专题重点期刊）
    通过条件：positive_hits ≥ min_positive_hits 且 score > 0
             且（negative_hits == 0 或 positive_hits ≥ negative_override_hits）

匹配大小写不敏感；名词词尾允许可选复数（s/es）。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import structlog
import yaml

from ..config import REPO_ROOT

log = structlog.get_logger("prefilter")

TOPICS_DIR = REPO_ROOT / "configs" / "topics"

# §2.3 验收下限；低于此值的包不允许以 v1 语义参与预筛
MIN_POSITIVE = 30
MIN_NEGATIVE = 10
MIN_VENUES = 20


class TopicPackError(Exception):
    """专题包不合法：显式失败（§3.1），不静默降级。"""


@dataclass(frozen=True)
class PrefilterConfig:
    min_positive_hits: int = 1
    negative_override_hits: int = 3


@dataclass
class TopicPack:
    id: str
    version: int
    display_name: str
    positive_terms: list[str]
    negative_terms: list[str]
    venues: list[str]
    prefilter: PrefilterConfig
    raw: dict = field(repr=False, default_factory=dict)

    # ---- 加载 ----

    @classmethod
    def load(
        cls, topic_id: str, version: int | None = None, topics_dir: Path = TOPICS_DIR
    ) -> TopicPack:
        """加载最高版本（或指定版本）。v1+ 强制 §2.3 下限校验。"""
        if version is None:
            candidates = sorted(
                (p for p in topics_dir.glob(f"{topic_id}.v*.yaml")),
                key=lambda p: int(p.stem.split(".v")[-1]),
            )
            if not candidates:
                raise TopicPackError(f"no pack for topic {topic_id!r} in {topics_dir}")
            path = candidates[-1]
        else:
            path = topics_dir / f"{topic_id}.v{version}.yaml"
            if not path.exists():
                raise TopicPackError(f"pack file missing: {path}")
        return cls.from_file(path)

    @classmethod
    def from_file(cls, path: Path) -> TopicPack:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        try:
            pack = cls(
                id=data["id"],
                version=int(data["version"]),
                display_name=data["display_name"],
                positive_terms=list(data["queries"]["positive_terms"]),
                negative_terms=list(data["queries"]["negative_terms"]),
                venues=list(data["venues"]["priority"]),
                prefilter=PrefilterConfig(**(data.get("prefilter") or {})),
                raw=data,
            )
        except (KeyError, TypeError) as exc:
            raise TopicPackError(f"{path.name}: malformed topic pack ({exc})") from exc
        if pack.version >= 1:
            pack.validate_acceptance_minimums(path.name)
        for term in (*pack.positive_terms, *pack.negative_terms):
            if not isinstance(term, str) or not term.strip():
                raise TopicPackError(f"{path.name}: empty term in queries")
        if len({t.lower() for t in pack.positive_terms}) != len(pack.positive_terms):
            raise TopicPackError(f"{path.name}: duplicate positive terms")
        return pack

    def validate_acceptance_minimums(self, name: str) -> None:
        problems = []
        if len(self.positive_terms) < MIN_POSITIVE:
            problems.append(f"positive {len(self.positive_terms)} < {MIN_POSITIVE}")
        if len(self.negative_terms) < MIN_NEGATIVE:
            problems.append(f"negative {len(self.negative_terms)} < {MIN_NEGATIVE}")
        if len(self.venues) < MIN_VENUES:
            problems.append(f"venues {len(self.venues)} < {MIN_VENUES}")
        if problems:
            raise TopicPackError(f"{name}: fails §2.3 acceptance minimums — {'; '.join(problems)}")


# ---- 匹配 ----


@lru_cache(maxsize=512)
def _term_pattern(term: str) -> re.Pattern[str]:
    """词组 → 大小写不敏感、词尾可选复数的正则。"""
    return re.compile(re.escape(term) + r"(?:s|es)?", re.IGNORECASE)


def _count_hits(terms: list[str], text: str) -> tuple[int, list[str]]:
    hits: list[str] = []
    for term in terms:
        if _term_pattern(term).search(text):
            hits.append(term)
    return len(hits), hits


def _venue_matches(pack: TopicPack, venue_name: str | None) -> bool:
    if not venue_name:
        return False
    v = venue_name.lower()
    return any(p.lower() in v for p in pack.venues)


@dataclass(frozen=True)
class PrefilterResult:
    topic_id: str
    pack_version: int
    passed: bool
    score: float
    positive_hits: int
    negative_hits: int
    matched_positive: list[str]
    matched_negative: list[str]
    venue_matched: bool

    @property
    def rationale(self) -> str:
        if self.passed:
            return (
                f"+{self.positive_hits} 正向 ({', '.join(self.matched_positive[:5])})"
                + (" + 重点期刊" if self.venue_matched else "")
                + (f" −{self.negative_hits} 排除碰撞" if self.negative_hits else "")
            )
        if self.negative_hits and self.positive_hits < self.positive_hits:
            return f"负向碰撞: {', '.join(self.matched_negative)}"
        return f"正向命中不足 ({self.positive_hits})"


def score_work(
    pack: TopicPack, *, title: str, abstract: str | None, venue_name: str | None
) -> PrefilterResult:
    """确定性打分：纯函数，同输入同输出（离线可测）。"""
    text = f"{title}\n{abstract or ''}"
    pos_hits, pos_terms = _count_hits(pack.positive_terms, text)
    neg_hits, neg_terms = _count_hits(pack.negative_terms, text)
    venue_hit = _venue_matches(pack, venue_name)

    venue_bonus = 0.5 if venue_hit else 0.0
    score = pos_hits * 1.0 + venue_bonus - neg_hits * 2.0

    cfg = pack.prefilter
    enough_positive = pos_hits >= cfg.min_positive_hits
    negatives_ok = neg_hits == 0 or pos_hits >= cfg.negative_override_hits
    passed = enough_positive and negatives_ok and score > 0

    return PrefilterResult(
        topic_id=pack.id,
        pack_version=pack.version,
        passed=passed,
        score=round(score, 3),
        positive_hits=pos_hits,
        negative_hits=neg_hits,
        matched_positive=pos_terms,
        matched_negative=neg_terms,
        venue_matched=venue_hit,
    )


def load_packs(topic_ids: list[str] | None = None) -> list[TopicPack]:
    """加载参与预筛的 v1+ 专题包（默认全部达标的包）。"""
    packs: list[TopicPack] = []
    if topic_ids is None:
        paths = sorted(TOPICS_DIR.glob("*.v*.yaml"))
        seen: dict[str, Path] = {}
        for p in paths:
            tid = p.name.split(".v")[0]
            ver = int(p.stem.split(".v")[-1])
            if tid not in seen or ver > int(seen[tid].stem.split(".v")[-1]):
                seen[tid] = p
        candidates = list(seen.values())
    else:
        candidates = [TOPICS_DIR / f"{t}.v1.yaml" for t in topic_ids]
        candidates = [c for c in candidates if c.exists()] or [
            p for t in topic_ids for p in TOPICS_DIR.glob(f"{t}.v*.yaml")
        ]
    for path in candidates:
        pack = TopicPack.from_file(path)
        if pack.version >= 1:
            packs.append(pack)  # v0 种子包不参与预筛（词表不足会造成假阴性）
        else:
            log.info("prefilter.skip_v0_pack", topic=pack.id)
    if not packs:
        raise TopicPackError("no v1+ topic packs available for prefilter")
    return packs
