"""社区评分（Epic F4，设计文档 §9.3）。

§9.3 公式 v1 子集：
    community_score = github_velocity_percentile
                    + code_and_data_availability
                    + cross_source_confirmation
                    - self_promotion_concentration（v1 未建模，恒 0，文档显式声明）

铁律：速度而非累计值（绝对 star 数不等于热度）；社区分只影响优先级，
不得覆盖证据质量门禁（§9.3 末句）。

velocity_percentile v1：无同龄论文分位数池（需要历史观测积累），用
启发式分桶代替并显式标注 heuristic=v1；多次观测可用真实 Δstars/天。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from ..sources.github_signals import GithubObservation


@dataclass(frozen=True)
class CommunityScore:
    score: float  # 0..1
    components: dict[str, float | str]
    evidence_urls: list[str]
    method: str = "heuristic-v1"

    @property
    def band(self) -> str:
        if self.score >= 0.7:
            return "high"
        if self.score >= 0.4:
            return "medium"
        return "low"


def velocity_bucket(stars_per_day: float) -> float:
    """stars/天 → 0..1 速度分（heuristic-v1 阈值，写入 components 供审视）。

    校准依据：学术工具 repo 真实分布（多数 <20★ 总量）；速度而非累计
    （§9.3）——分母始终是仓库年龄。
    """
    if stars_per_day >= 1.0:
        return 1.0
    if stars_per_day >= 0.1:
        return 0.8
    if stars_per_day >= 0.02:
        return 0.5
    if stars_per_day > 0:
        return 0.25
    return 0.0


def score_github(obs: GithubObservation, now: datetime | None = None) -> CommunityScore:
    """单一 GitHub 观测的评分。无信号（repo 不存在）由调用方给 0 分。"""
    now = now or datetime.now(UTC)
    age_days = 1.0
    if obs.created_at:
        created = datetime.fromisoformat(obs.created_at)
        age_days = max((now - created).total_seconds() / 86400, 1.0)
    stars_per_day = obs.stars / age_days

    velocity = velocity_bucket(stars_per_day)
    # 代码可用性：repo 存在即有代码；近期推送加分（维护中）
    pushed_recently = False
    if obs.pushed_at:
        pushed = datetime.fromisoformat(obs.pushed_at)
        pushed_recently = (now - pushed).total_seconds() < 180 * 86400
    availability = 0.6 + (0.4 if pushed_recently else 0.0)

    # 匹配置信度折扣：medium 匹配打八折（防止同名误配抬高热度）
    confidence_factor = 1.0 if obs.confidence == "high" else 0.8

    score = min(velocity * 0.55 + availability * 0.45, 1.0) * confidence_factor
    return CommunityScore(
        score=round(score, 3),
        components={
            "stars_per_day": round(stars_per_day, 4),
            "velocity_bucket": velocity,
            "code_availability": availability,
            "pushed_recently": pushed_recently,
            "match_confidence": obs.confidence,
            "matched_terms": ",".join(obs.matched_terms),
            "cross_source_confirmation": 0.0,  # v1 仅 GitHub 单源，显式为 0
            "self_promotion_concentration": 0.0,  # v1 未建模，显式为 0
        },
        evidence_urls=[obs.html_url],
    )


def no_signal_score() -> CommunityScore:
    """无任何社区信号：显式 0 分，不补估计值（§13.2）。"""
    return CommunityScore(
        score=0.0,
        components={"reason": "no community signal observed"},
        evidence_urls=[],
    )


CROSS_SOURCE_BONUS = 0.1


def score_citations(
    citation_count: int,
    influential_count: int,
    publication_date: str | None,
    now: datetime | None = None,
) -> CommunityScore:
    """学术侧速度：引用数/月龄（§9.1 短期引用增长；速度而非累计，同 GitHub 铁律）。"""
    now = now or datetime.now(UTC)
    age_months = 1.0
    if publication_date:
        try:
            pub = datetime.fromisoformat(publication_date)
            if pub.tzinfo is None:
                pub = pub.replace(tzinfo=UTC)
            age_months = max((now - pub).total_seconds() / (86400 * 30), 1.0)
        except ValueError:
            pass
    per_month = citation_count / age_months
    # 学术引用节奏远慢于 GitHub star：0.5/月已属快
    if per_month >= 1.0:
        velocity = 1.0
    elif per_month >= 0.2:
        velocity = 0.8
    elif per_month >= 0.05:
        velocity = 0.5
    elif per_month > 0:
        velocity = 0.25
    else:
        velocity = 0.0
    influential_boost = min(influential_count * 0.1, 0.2)
    score = min(velocity * 0.85 + influential_boost, 1.0)
    return CommunityScore(
        score=round(score, 3),
        components={
            "citations_per_month": round(per_month, 4),
            "citation_count": citation_count,
            "influential_citations": influential_count,
            "velocity_bucket": velocity,
            "method": "citation-velocity-v1",
        },
        evidence_urls=[],
    )


def combine_signals(*scores: CommunityScore | None, confirmed: bool = False) -> CommunityScore:
    """多源社区分合并：取最强源 + 双源印证加分（§9.3 公式实用化）。"""
    present = [s for s in scores if s is not None]
    if not present:
        return no_signal_score()
    best = max(present, key=lambda s: s.score)
    if confirmed and len(present) >= 2:
        return apply_cross_source_confirmation(best)
    return best


def apply_cross_source_confirmation(score: CommunityScore) -> CommunityScore:
    """双源印证（GitHub 直连 + Tavily 网页）加分（§9.3 cross_source_confirmation）。

    返回新对象（原评分不可变）；components 显式更新，保持可解释。
    """
    components = dict(score.components)
    components["cross_source_confirmation"] = CROSS_SOURCE_BONUS
    return CommunityScore(
        score=round(min(score.score + CROSS_SOURCE_BONUS, 1.0), 3),
        components=components,
        evidence_urls=list(score.evidence_urls),
        method=score.method,
    )
