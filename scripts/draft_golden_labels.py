"""黄金集 AI 起草标注器（C5 加速器，2026-08-27）。

三纪律（见 docs/v1-readiness.md 黄金集讨论）：
1. 独立抽样：宽口径搜索（如 "splicing" 不带 "deep learning"），
   不用预筛已选中的论文——避免自己考自己；
2. 低置信度必须人复核：draft 文件里 needs_review=true 的条目逐条看；
3. 一致率可统计：--reconcile 对比人改判比例 = 标注质量度量。

产物：tests/golden/drafts/<topic>-draft.jsonl（label_source=ai-drafted）。
人复核后把条目改为 "label_source": "ai-drafted+human-verified" 并合入
tests/golden/topics/<topic>.jsonl。

用法：
  uv run python scripts/draft_golden_labels.py --topic ai_rna_splicing --count 10
  uv run python scripts/draft_golden_labels.py --topic ai_rna_splicing --reconcile
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

_REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_REPO / "src"))
sys.path.insert(0, str(_REPO))

from scripts.run_scheduled import load_dotenv

load_dotenv(_REPO / ".env")

from academic_brief.config import load_settings
from academic_brief.ranking.prefilter import TopicPack

LABEL_PROMPT = """你是学术专题的标注员。判断下述论文是否属于该专题的范围内。

专题：{display_name}
范围定义：{scope}
判定要点：必须在专题的科学问题域内，且使用/提出计算方法（机器学习/深度学习/
统计建模）；纯湿实验、纯临床、纯工程（机械/光纤等词汇碰撞）都算范围外。

论文标题：{title}
摘要：{abstract}

输出 JSON：{{"label": "in_scope" 或 "out_of_scope", "confidence": "high"/"medium"/"low", "reason": "一句话理由（中文）"}}
只输出 JSON。"""


def _fetch_candidates(topic_pack: TopicPack, count: int) -> list[dict]:
    """独立抽样：宽口径查询（专题核心词，不带方法学限定词）。"""

    from datetime import timedelta

    from academic_brief.sources.base import RateLimitedTransport
    from academic_brief.sources.europepmc import EuropePmcAdapter

    broad = topic_pack.positive_terms[0]  # 如 "alternative splicing"
    method_term = "deep learning OR machine learning"  # 方法学臂：正样本主要来源
    transport = RateLimitedTransport(min_interval=1.1)
    cursor = (datetime.now(UTC) - timedelta(days=90)).date().isoformat()  # 宽窗口抽样
    seen: set[str] = set()
    out: list[dict] = []

    def _pull(query: str, n: int) -> None:
        adapter = EuropePmcAdapter(transport, query=query, pagesize=n)
        for i in adapter.discover(cursor=cursor).items:
            key = f"{i.source_id}:{i.external_id}"
            if key in seen:
                continue
            seen.add(key)
            out.append(
                {
                    "id": key,
                    "title": i.payload.get("title", ""),
                    "abstract": i.payload.get("abstract") or "",
                    "doi": i.payload.get("doi"),
                }
            )

    half = max(count // 2, 1)
    _pull(f'"{broad}"', half)  # 宽口径臂（负样本为主）
    _pull(f'"{broad}" AND ({method_term})', count - half)  # 方法学臂（正样本为主）
    return out[:count]


def _label_with_llm(pack: TopicPack, candidates: list[dict]) -> list[dict]:
    import os

    from academic_brief.agents.llm_analyzer import LlmClient
    from academic_brief.agents.rule_analyzer import AnalysisError

    key = os.environ.get("LLM_API_KEY")
    if not key:
        raise SystemExit("需要 LLM_API_KEY（AI 起草模式）")
    client = LlmClient(
        key,
        os.environ.get("LLM_BASE_URL", "https://api.deepseek.com"),
        os.environ.get("LLM_MODEL", "deepseek-chat"),
    )
    scope = " ".join(str(pack.raw.get("scope_notes", "")).split())
    results = []
    for c in candidates:
        prompt = LABEL_PROMPT.format(
            display_name=pack.display_name,
            scope=scope[:400],
            title=c["title"],
            abstract=(c["abstract"] or "(无摘要)")[:1500],
        )
        try:
            raw = client.complete("你是严谨的学术标注员，只输出 JSON。", prompt)
            doc = json.loads(raw.strip().strip("`").removeprefix("json").strip())
            label = doc.get("label")
            if label not in ("in_scope", "out_of_scope"):
                raise ValueError(f"bad label {label!r}")
            c_out = dict(c)
            c_out.update(
                {
                    "expected_topics": [pack.id] if label == "in_scope" else [],
                    "label_source": "ai-drafted",
                    "ai_label": label,
                    "ai_confidence": doc.get("confidence", "low"),
                    "ai_reason": str(doc.get("reason", ""))[:200],
                    "needs_review": doc.get("confidence") != "high",
                    "venue": None,
                }
            )
            results.append(c_out)
            print(f"  {label:12} [{doc.get('confidence', '?'):6}] {c['title'][:60]}")
        except (AnalysisError, json.JSONDecodeError, ValueError) as exc:
            print(f"  SKIP ({exc}): {c['title'][:50]}")
    return results


def _reconcile(draft_path: Path, golden_path: Path) -> None:
    """统计人机一致率：draft 中被复核条目 vs 改判比例。"""
    draft = [json.loads(line) for line in draft_path.read_text().splitlines() if line.strip()]
    reviewed = [d for d in draft if "human_verdict" in d]
    if not reviewed:
        print(
            '尚无人复核条目（在 draft 文件的条目里加 "human_verdict": "in_scope"/"out_of_scope" 后重跑）'
        )
        return
    agree = sum(1 for d in reviewed if d["human_verdict"] == d["ai_label"])
    print(f"已复核 {len(reviewed)} 条；人机一致 {agree} 条（一致率 {agree / len(reviewed):.0%}）")
    flipped = [d for d in reviewed if d["human_verdict"] != d["ai_label"]]
    for d in flipped[:5]:
        print(f"  改判: {d['ai_label']} → {d['human_verdict']} | {d['title'][:50]}")
    # 已复核且一致/改判后 → 生成可合入黄金集的行
    out = []
    for d in reviewed:
        out.append(
            {
                "id": d["id"].replace(":", "-"),
                "title": d["title"],
                "abstract": d.get("abstract") or "",
                "venue": None,
                "expected_topics": [d["human_verdict"].replace("in_scope", "TOPIC")]
                if d["human_verdict"] == "in_scope"
                else [],
                "label_source": "ai-drafted+human-verified",
            }
        )
    for row in out:
        row["expected_topics"] = [row_expected(row, reviewed)]
    print(f"复核完成：{len(out)} 条可合入（复制到 {golden_path}，把 TOPIC 占位替换为专题 id）")


def row_expected(row: dict, reviewed: list[dict]) -> str:
    src = next(
        d for d in reviewed if d["id"] == row["id"].replace("-", ":") or d["title"] == row["title"]
    )
    return src.get("topic_id", "TOPIC")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--topic", default="ai_rna_splicing")
    parser.add_argument("--count", type=int, default=10)
    parser.add_argument("--reconcile", action="store_true")
    args = parser.parse_args()

    settings = load_settings()
    pack = TopicPack.load(args.topic)
    drafts_dir = settings.repo_root / "tests" / "golden" / "drafts"
    drafts_dir.mkdir(parents=True, exist_ok=True)
    draft_path = drafts_dir / f"{args.topic}-draft.jsonl"
    golden_path = settings.repo_root / "tests" / "golden" / "topics" / f"{args.topic}.jsonl"

    if args.reconcile:
        _reconcile(draft_path, golden_path)
        return 0

    print(f"抽样（宽口径独立查询，不含方法学限定）：{pack.positive_terms[0]!r}")
    candidates = _fetch_candidates(pack, args.count)
    print(f"取到 {len(candidates)} 条候选，LLM 逐条标注…")
    results = _label_with_llm(pack, candidates)

    existing = []
    if draft_path.exists():
        existing = [
            json.loads(line) for line in draft_path.read_text().splitlines() if line.strip()
        ]
    seen = {d["id"] for d in existing}
    merged = existing + [r for r in results if r["id"] not in seen]
    draft_path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in merged) + "\n")

    n_in = sum(1 for r in merged if r.get("ai_label") == "in_scope")
    n_review = sum(1 for r in merged if r.get("needs_review"))
    print(
        f"\n累计 {len(merged)} 条（in_scope {n_in} / out {len(merged) - n_in}）；"
        f"需人工复核 {n_review} 条 → {draft_path}"
    )
    print(
        '下一步：逐条看 needs_review=true 的；确认后加 "human_verdict" 字段，'
        "然后跑 --reconcile 统计一致率并合入黄金集。"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
