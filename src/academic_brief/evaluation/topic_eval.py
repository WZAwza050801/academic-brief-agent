"""专题预筛离线评测（Epic F6/C5，设计文档 §16）。

黄金集：tests/golden/topics/<topic>.jsonl，每行
  {id, title, abstract, venue, expected_topics, label_source}

范围规则：expected_topics 中不属于当前 v1 参评包的专题视为 not-in-scope，
既不算 FN 也不算 TN 维度的负样本标记（v0 包不参与预筛）。

指标：每专题 Precision / Recall / F1（条目级）+ Precision@10（按分数排序）。
验收专项（§21 Phase 2）：RNA splicing 必须召回 SpliceAI/SpTransformer 同类
（pos-spliceai / pos-sptransformer / pos-splam），并拒绝机械 splicing
（label_source=designed-collision 且 expected 不含本专题的条目）。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from ..config import REPO_ROOT
from ..ranking.prefilter import TopicPack, load_packs, score_work

GOLDEN_DIR = REPO_ROOT / "tests" / "golden" / "topics"

MUST_RECALL = {
    "ai_rna_splicing": ["pos-spliceai", "pos-sptransformer", "pos-splam"],
}
MUST_REJECT_PREFIXES = {
    "ai_rna_splicing": [
        "neg-mech-",
        "neg-fiber-",
        "neg-film-",
        "neg-knot-",
        "neg-rail-",
        "neg-cable-",
    ],
}


@dataclass
class TopicMetrics:
    topic_id: str
    tp: int = 0
    fp: int = 0
    fn: int = 0
    tn: int = 0
    precision_at_10: float | None = None
    false_positives: list[str] = field(default_factory=list)
    false_negatives: list[str] = field(default_factory=list)

    @property
    def precision(self) -> float:
        denom = self.tp + self.fp
        return self.tp / denom if denom else 0.0

    @property
    def recall(self) -> float:
        denom = self.tp + self.fn
        return self.tp / denom if denom else 0.0

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if p + r else 0.0


@dataclass
class EvalReport:
    golden_counts: dict[str, int]
    metrics: dict[str, TopicMetrics]
    must_recall_missed: dict[str, list[str]] = field(default_factory=dict)
    must_reject_violated: dict[str, list[str]] = field(default_factory=dict)

    @property
    def macro_f1(self) -> float:
        vals = [m.f1 for m in self.metrics.values()]
        return sum(vals) / len(vals) if vals else 0.0

    def render_text(self) -> str:
        lines = ["专题预筛评测（黄金集种子）", "=" * 40]
        for tid, m in self.metrics.items():
            lines.append(
                f"{tid}: P={m.precision:.3f} R={m.recall:.3f} F1={m.f1:.3f} "
                f"P@10={m.precision_at_10 if m.precision_at_10 is None else round(m.precision_at_10, 3)} "
                f"(tp={m.tp} fp={m.fp} fn={m.fn} tn={m.tn}, golden={self.golden_counts[tid]})"
            )
        lines.append(f"macro F1 = {self.macro_f1:.3f}")
        for tid, missed in self.must_recall_missed.items():
            lines.append(f"!! {tid} 必召回缺失: {missed}")
        for tid, violated in self.must_reject_violated.items():
            lines.append(f"!! {tid} 必拒绝违例: {violated}")
        if not self.must_recall_missed and not self.must_reject_violated:
            lines.append("专项验收（SpliceAI 系召回 / 机械域排除）：通过")
        return "\n".join(lines)


def load_golden(topic_id: str, golden_dir: Path = GOLDEN_DIR) -> list[dict]:
    path = golden_dir / f"{topic_id}.jsonl"
    if not path.exists():
        raise FileNotFoundError(f"golden set missing: {path}")
    rows = [
        json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()
    ]
    for r in rows:
        if not {"id", "title", "expected_topics"} <= set(r):
            raise ValueError(f"golden row malformed: {r}")
    return rows


def evaluate_packs(
    packs: list[TopicPack] | None = None,
    golden_dir: Path = GOLDEN_DIR,
) -> EvalReport:
    """对每个参评专题跑其黄金集（其他专题的黄金文件也并入负样本池）。"""
    packs = packs or load_packs()
    pack_by_id = {p.id: p for p in packs}
    scope = set(pack_by_id)

    # 黄金池 = 各参评专题黄金集的并集（去重 by id）
    pool: dict[str, dict] = {}
    counts: dict[str, int] = {}
    for tid in pack_by_id:
        rows = load_golden(tid, golden_dir)
        counts[tid] = len(rows)
        for r in rows:
            if r["id"] in pool:
                # 合并 expected_topics（同一文献可能出现在多个专题黄金集）
                merged = set(pool[r["id"]]["expected_topics"]) | set(r["expected_topics"])
                pool[r["id"]]["expected_topics"] = sorted(merged)
            else:
                pool[r["id"]] = r
    items = sorted(pool.values(), key=lambda r: r["id"])

    report = EvalReport(
        golden_counts=counts, metrics={tid: TopicMetrics(tid) for tid in pack_by_id}
    )
    scored: dict[str, list[tuple[float, bool, str]]] = {tid: [] for tid in pack_by_id}

    for item in items:
        expected_in_scope = set(item["expected_topics"]) & scope
        for tid, pack in pack_by_id.items():
            result = score_work(
                pack,
                title=item["title"],
                abstract=item.get("abstract"),
                venue_name=item.get("venue"),
            )
            predicted = result.passed
            expected = tid in expected_in_scope
            m = report.metrics[tid]
            if predicted and expected:
                m.tp += 1
            elif predicted and not expected:
                m.fp += 1
                m.false_positives.append(item["id"])
            elif not predicted and expected:
                m.fn += 1
                m.false_negatives.append(item["id"])
            else:
                m.tn += 1
            scored[tid].append((result.score, predicted and expected, item["id"]))

    # Precision@10：分数降序取前 10
    for tid, lst in scored.items():
        top = sorted(lst, key=lambda x: x[0], reverse=True)[:10]
        hits = sum(1 for _s, hit, _i in top if hit)
        report.metrics[tid].precision_at_10 = hits / len(top) if top else None

    # 专项验收
    for tid, must_ids in MUST_RECALL.items():
        if tid in pack_by_id:
            missed = [i for i in must_ids if i in report.metrics[tid].false_negatives]
            if missed:
                report.must_recall_missed[tid] = missed
    for tid, prefixes in MUST_REJECT_PREFIXES.items():
        if tid in pack_by_id:
            violated = [
                fp for fp in report.metrics[tid].false_positives if fp.startswith(tuple(prefixes))
            ]
            if violated:
                report.must_reject_violated[tid] = violated

    return report
