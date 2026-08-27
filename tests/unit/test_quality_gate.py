"""组装与门禁测试（§13.1）。

分层意图：坏 brief 在 assemble_digest 就被契约拦下；quality_gate 负责对
"已经组装好的对象"做发布前复检（tier 合法、brief 复验、evidence_ref 可解析、
密钥/提示词泄漏、禁词与内部路径——S4 扩充，审查 P1-4）。
"""

from __future__ import annotations

import uuid

import pytest

from academic_brief.schemas.validation import ContractViolation
from academic_brief.verification.quality_gate import quality_gate
from academic_brief.workflows.phase0_smoke import assemble_digest


class _W:  # 模拟 Work 的最小接口，不依赖数据库
    id = uuid.uuid4()
    title = "Test Paper: subtitle"
    canonical_doi = "10.1/test"
    peer_review_status = "preprint"


def _raw_digest(items: list[dict], **extra) -> dict:
    """绕过组装校验的最小 digest 骨架，专测门禁自身逻辑。"""
    digest = {"digest_type": "daily", "items": items}
    digest.update(extra)
    return digest


def test_assemble_then_gate_passes(settings, valid_brief):
    digest = assemble_digest([(_W(), valid_brief, "featured")], settings, run_id=str(uuid.uuid4()))
    quality_gate(digest)  # 不抛即通过
    assert digest["digest_type"] == "daily"
    assert digest["items"][0]["tier"] == "featured"


def test_assemble_rejects_broken_brief_early(settings):
    """坏数据到不了门禁：组装阶段即抛 ContractViolation（失败显式 §3.1）。"""
    with pytest.raises(ContractViolation):
        assemble_digest([(_W(), {"paper_id": "not-uuid"}, "featured")], settings, str(uuid.uuid4()))


def test_gate_rejects_invalid_brief(settings, valid_brief):
    """门禁独立复验：非法 confidence 必须被拒绝并收集问题。"""
    bad = dict(valid_brief)
    bad["confidence"] = "definitely"
    with pytest.raises(RuntimeError, match="quality gate rejected"):
        quality_gate(_raw_digest([{"paper_brief": bad, "tier": "featured"}]))


def test_gate_rejects_invalid_tier(settings, valid_brief):
    with pytest.raises(RuntimeError, match="invalid tier"):
        quality_gate(_raw_digest([{"paper_brief": valid_brief, "tier": "frontpage"}]))


def test_gate_collects_all_problems(settings, valid_brief):
    bad1 = dict(valid_brief)
    bad1.pop("problem")
    bad2 = dict(valid_brief)
    bad2["confidence"] = "certain"
    with pytest.raises(RuntimeError) as exc_info:
        quality_gate(
            _raw_digest(
                [
                    {"paper_brief": bad1, "tier": "featured"},
                    {"paper_brief": bad2, "tier": "scan"},
                ]
            )
        )
    msg = str(exc_info.value)
    assert "contract violation" in msg  # 两条都收集，而非遇错即停


# ---- S4：evidence_ref 可解析性（§13.1 论文身份与链接可解析）----


def test_gate_resolves_evidence_refs_against_authorized_spans(valid_brief):
    work_id = valid_brief["paper_id"]
    brief = dict(valid_brief)
    brief["main_findings"] = [{"statement": "Accuracy 98.7% on HS3D.", "evidence_ref": "span-aaa"}]
    # 引用不在授权集 → 拒绝
    with pytest.raises(RuntimeError, match="not in authorized spans"):
        quality_gate(
            _raw_digest([{"paper_brief": brief, "tier": "featured"}]),
            evidence_span_ids={work_id: {"span-bbb"}},
        )
    # 引用在授权集 → 通过
    quality_gate(
        _raw_digest([{"paper_brief": brief, "tier": "featured"}]),
        evidence_span_ids={work_id: {"span-aaa", "span-bbb"}},
    )


def test_gate_rejects_finding_without_ref_and_missing_work(valid_brief):
    no_ref = dict(valid_brief)
    no_ref["main_findings"] = [{"statement": "Something.", "evidence_ref": ""}]
    with pytest.raises(RuntimeError, match="without evidence_ref"):
        quality_gate(_raw_digest([{"paper_brief": no_ref, "tier": "topic"}]))

    # 提供映射但缺该 work → 授权集为空，任何引用都不可解析
    with_ref = dict(valid_brief)
    with_ref["main_findings"] = [{"statement": "Something.", "evidence_ref": "span-x"}]
    with pytest.raises(RuntimeError, match="not in authorized spans"):
        quality_gate(
            _raw_digest([{"paper_brief": with_ref, "tier": "topic"}]),
            evidence_span_ids={"other-work": {"span-x"}},
        )


def test_gate_without_span_mapping_skips_resolvability(valid_brief):
    """不提供映射 → 跳过可解析性检查（调用方负责，如 phase0/weekly）。"""
    brief = dict(valid_brief)
    brief["main_findings"] = [{"statement": "Accuracy 98.7%.", "evidence_ref": "span-any"}]
    quality_gate(_raw_digest([{"paper_brief": brief, "tier": "featured"}]))  # 不抛


def test_gate_checks_top_level_evidence_refs(valid_brief):
    work_id = valid_brief["paper_id"]
    brief = dict(valid_brief)
    brief["evidence_refs"] = [{"span_id": "span-ghost", "section": None, "page": None}]
    with pytest.raises(RuntimeError, match="evidence_refs span span-ghost"):
        quality_gate(
            _raw_digest([{"paper_brief": brief, "tier": "topic"}]),
            evidence_span_ids={work_id: {"span-real"}},
        )


# ---- S4：密钥与内部信息泄漏（§13.1 第 10 条）----


@pytest.mark.parametrize(
    ("field", "poison", "label"),
    [
        ("one_sentence", "模型性能优异（key sk-abcdef0123456789abcdef）", "secret leak"),
        ("method", "调用内部服务 Bearer abcdefghijklmnop123", "secret leak"),
        (
            "problem",
            "webhook https://open.feishu.cn/open-apis/bot/v2/hook/xxx 上报到群",
            "secret leak",
        ),
        ("one_sentence", "证据段（授权材料，id 即引用锚点）：如下", "prompt leak"),
        ("method", "上次输出被门禁拒绝（数值核验失败）。", "prompt leak"),
    ],
)
def test_gate_rejects_secret_and_prompt_leaks(valid_brief, field, poison, label):
    bad = dict(valid_brief)
    bad[field] = poison
    with pytest.raises(RuntimeError, match=label):
        quality_gate(_raw_digest([{"paper_brief": bad, "tier": "featured"}]))


def test_gate_rejects_internal_path_in_system_text(valid_brief):
    """内部绝对路径：系统书写字段（reason_selected）拦截；论文引用字段放过。"""
    digest = _raw_digest([{"paper_brief": valid_brief, "tier": "featured"}])
    digest["items"][0]["reason_selected"] = "解析自 /Users/dev/secret_dir/paper.xml"
    with pytest.raises(RuntimeError, match="internal path leak"):
        quality_gate(digest)

    # 论文原文引用 /home/ 示例路径：不是泄漏，不拦
    quoted = dict(valid_brief)
    quoted["method"] = "数据存放于 /home/dataset/hs3d 目录（论文原文引用）。"
    quality_gate(_raw_digest([{"paper_brief": quoted, "tier": "topic"}]))


# ---- S4：禁词（§10.3 措辞纪律，作用于系统书写字段）----


def test_gate_rejects_banned_word_in_daily_summary(valid_brief):
    digest = _raw_digest([{"paper_brief": valid_brief, "tier": "featured"}])
    digest["situation_summary"] = "今日出现突破性进展"
    with pytest.raises(RuntimeError, match="banned word"):
        quality_gate(digest)


def test_gate_allows_banned_word_in_paper_quote_but_not_reason(valid_brief):
    """major_alert 摘要嵌入论文首句（引用）不扫禁词；reason_selected 是系统措辞要扫。"""
    digest = _raw_digest(
        [{"paper_brief": valid_brief, "tier": "featured"}], digest_type="major_alert"
    )
    digest["situation_summary"] = "【高优先级论文提醒】A breakthrough in splicing prediction."
    quality_gate(digest)  # 引用不拦

    digest["items"][0]["reason_selected"] = "触发：disruptive 新方法上线"
    with pytest.raises(RuntimeError, match="banned word"):
        quality_gate(digest)


def test_gate_rejects_banned_word_in_weekly_trend_note(valid_brief):
    digest = _raw_digest([{"paper_brief": valid_brief, "tier": "topic"}], digest_type="weekly")
    digest["topic_sections"] = [
        {"topic_id": "t", "title": "t", "entries": [], "trend_note": "该方向出现颠覆性方法"}
    ]
    with pytest.raises(RuntimeError, match="banned word"):
        quality_gate(digest)
