"""专题包加载与 §2.3 验收下限校验。"""

from __future__ import annotations

from pathlib import Path

import pytest

from academic_brief.ranking.prefilter import MIN_POSITIVE, TopicPack, TopicPackError, load_packs


def test_load_latest_version():
    pack = TopicPack.load("ai_rna_splicing")
    assert pack.id == "ai_rna_splicing"
    assert pack.version >= 1


def test_v1_packs_meet_acceptance_minimums():
    for tid in ("ai_rna_splicing", "medical_imaging_cv"):
        pack = TopicPack.load(tid)
        assert len(pack.positive_terms) >= MIN_POSITIVE
        assert len(pack.negative_terms) >= 10
        assert len(pack.venues) >= 20


def test_load_packs_only_returns_v1():
    ids = {p.id for p in load_packs()}
    assert "ai_rna_splicing" in ids
    assert "biosignal_wearables" not in ids  # v0 不参与预筛


def test_subminimum_pack_rejected(tmp_path: Path):
    bad = tmp_path / "bad_topic.v1.yaml"
    bad.write_text(
        """
id: bad_topic
version: 1
display_name: Bad
queries:
  positive_terms: [only one term]
  negative_terms: [x]
venues:
  priority: [Some Journal]
""",
        encoding="utf-8",
    )
    with pytest.raises(TopicPackError, match="acceptance minimums"):
        TopicPack.from_file(bad)


def test_duplicate_positive_terms_rejected(tmp_path: Path):
    bad = tmp_path / "dup.v1.yaml"
    body = "id: dup\nversion: 1\ndisplay_name: D\nqueries:\n  positive_terms:\n"
    body += "".join(f"    - term{i}\n" for i in range(35))
    body += "  negative_terms:\n" + "".join(f"    - neg{i}\n" for i in range(12))
    body += "venues:\n  priority:\n" + "".join(f"    - Journal {i}\n" for i in range(22))
    body += "    - term1\n"
    # 造重复：在 positive 里 term1 出现两次
    body = body.replace("    - term1\n", "    - term1\n    - TERM1\n", 1)
    bad.write_text(body, encoding="utf-8")
    with pytest.raises(TopicPackError, match="duplicate positive"):
        TopicPack.from_file(bad)


def test_missing_pack_raises():
    with pytest.raises(TopicPackError):
        TopicPack.load("no_such_topic")
