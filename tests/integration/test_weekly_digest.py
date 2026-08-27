"""周报端到端集成（§21 Phase 6 验收）：

趋势不是日报拼接（共现趋势结构）；跨论文趋势多篇证据；HTML+PDF 同一内容对象；
PDF 损坏不发布；邮件未配置优雅 skip；本周已发布幂等封闭。
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from academic_brief.config import load_settings
from academic_brief.models import DeliveryAttempt, Digest
from academic_brief.normalization.ingest import ingest_raw
from academic_brief.sources.base import StaticTransport
from academic_brief.workflows.fulltext_pipeline import run_fulltext_pipeline
from academic_brief.workflows.topic_tagging import run_topic_tagging
from academic_brief.workflows.weekly_digest import run_weekly

pytestmark = pytest.mark.integration

ROOT = Path(load_settings().repo_root)
FIX = ROOT / "tests" / "fixtures"


def make_factory():
    engine = create_engine(load_settings().db_url)
    return sessionmaker(bind=engine, expire_on_commit=False)


@pytest.fixture()
def clean_db(db_ready):
    from sqlalchemy import text

    engine = create_engine(load_settings().db_url)
    with engine.begin() as conn:
        for table in (
            "delivery_attempts",
            "digest_items",
            "digests",
            "community_items",
            "assessments",
            "evidence_spans",
            "fulltext_assets",
            "source_records",
            "work_versions",
            "works",
            "source_state",
            "work_topics",
        ):
            conn.execute(text(f"DELETE FROM {table}"))


def _seed_week(factory):
    """三篇同主题论文（两篇共享 splice site prediction → 趋势）+ 一篇异主题。"""
    rows = [
        (
            "pubmed",
            "36203144",
            {
                "pmid": "36203144",
                "pmcid": "PMC9535948",
                "doi": "10.1186/s12859-022-04971-w",
                "title": "EnsembleSplice: ensemble deep learning model for splice site prediction",
                "abstract": "Ensemble approach for splice site prediction with high accuracy on HS3D.",
                "authors": [{"display_name": "Bilal Ahmed"}],
                "venue": {"name": "BMC Bioinformatics"},
                "dates": {"published_online_at": "2022-10-06"},
            },
        ),
        (
            "pubmed",
            "37546880",
            {
                "pmid": "37546880",
                "doi": "10.1101/2023.07.27.550754",
                "title": "Splam: a deep-learning-based splice site predictor",
                "abstract": "Splam improves splice site prediction for spliced alignments.",
                "authors": [{"display_name": "Kuan-Hao Chao"}],
                "dates": {"published_online_at": "2023-07-29"},
            },
        ),
        (
            "pubmed",
            "41606153",
            {
                "pmid": "41606153",
                "doi": "10.1038/s41586-025-10014-0",
                "title": "AlphaGenome: regulatory variant effect prediction across modalities",
                "abstract": "A unified model predicts variant effects including splicing.",
                "authors": [{"display_name": "Avanti Shrikumar"}],
                "venue": {"name": "Nature"},
                "dates": {"published_online_at": "2026-01-28"},
            },
        ),
        (
            "arxiv",
            "2601.55555v1",
            {
                "arxiv_id": "2601.55555v1",
                "title": "A medical image segmentation study with nnU-Net",
                "abstract": "We segment tumors on MRI with self-configuring networks.",
                "authors": [{"display_name": "Iris Kim"}],
                "dates": {"preprint_date": "2026-08-20"},
                "is_preprint": True,
            },
        ),
    ]
    with factory() as s:
        for source, ext, payload in rows:
            ingest_raw(s, source, ext, payload, parser_version="test.v0")
        s.commit()


def test_weekly_end_to_end_with_pdf(clean_db):
    factory = make_factory()
    settings = load_settings()
    _seed_week(factory)
    run_fulltext_pipeline(
        factory,
        StaticTransport(
            {"fullTextXML": (FIX / "fulltext" / "epmc_fulltext_pmc9535948.xml").read_text()}
        ),
        "t@example.org",
        run_id=str(uuid.uuid4()),
    )
    run_topic_tagging(factory, limit=50, run_id=str(uuid.uuid4()))

    now = datetime.now(UTC)
    r1 = run_weekly(factory, settings, run_id=str(uuid.uuid4()), now=now)
    # 允许的唯一错误类别：pdf 导出失败（CI 的 Linux 无 Chrome，按设计优雅降级 §21）
    assert r1.errors == [] or all(e.startswith("pdf:") for e in r1.errors)
    assert r1.papers >= 3
    assert r1.trends >= 1, "两篇 splice site prediction 共现必须成趋势"
    assert not r1.degraded

    # §21 验收：邮件和 PDF 与 HTML 使用同一内容对象（同一 digest_id 落库）
    with factory() as s:
        digests = s.execute(select(Digest).where(Digest.digest_type == "weekly")).scalars().all()
        assert len(digests) == 1
        payload = digests[0].payload
        # 趋势不是日报拼接：topic_sections 带共现 trend_note 且引用多篇
        splicing = next(
            sec for sec in payload["topic_sections"] if sec["topic_id"] == "ai_rna_splicing"
        )
        assert splicing["trend_note"] and "共现趋势" in splicing["trend_note"]
        assert "EnsembleSplice" in splicing["trend_note"] and "Splam" in splicing["trend_note"]
        attempts = {a.channel: a for a in s.execute(select(DeliveryAttempt)).scalars().all()}
        assert attempts["html"].status == "sent"
        assert attempts["email"].status == "skipped"  # SMTP 未配置
        assert attempts["pdf"].status in ("sent", "failed")  # Chrome 在 CI 可能缺失

    # HTML 产物（BRIEF_OUTPUT_DIR 重定向的临时目录）
    html = Path(r1.html_path or "")
    assert html.exists() and "共现趋势" in html.read_text(encoding="utf-8")

    # PDF：本机 Chrome 可用时应产出有效文件；失败也不发布损坏文件
    if r1.pdf_path:
        pdf = Path(r1.pdf_path)
        assert pdf.read_bytes()[:5] == b"%PDF-" and pdf.stat().st_size > 10000

    # 本周幂等封闭
    r2 = run_weekly(factory, settings, run_id=str(uuid.uuid4()), now=now)
    assert r2.skipped_rerun and r2.pdf_path is None
    with factory() as s:
        assert (
            len(s.execute(select(Digest).where(Digest.digest_type == "weekly")).scalars().all())
            == 1
        )


def test_weekly_degrades_to_index_when_no_trends(clean_db):
    """零趋势 → 结构化索引版（degraded），不硬凑（§13.2）。"""
    factory = make_factory()
    settings = load_settings()
    with factory() as s:
        ingest_raw(
            s,
            "arxiv",
            "2601.77777v1",
            {
                "arxiv_id": "2601.77777v1",
                "title": "A lone medical image registration study",
                "abstract": "Deformable registration of longitudinal brain MRI with learning.",
                "authors": [{"display_name": "Solo Author"}],
                "dates": {"preprint_date": "2026-08-25"},
                "is_preprint": True,
            },
            parser_version="test.v0",
        )
        s.commit()
    run_topic_tagging(factory, limit=50, run_id=str(uuid.uuid4()))

    r = run_weekly(factory, settings, run_id=str(uuid.uuid4()), now=datetime.now(UTC))
    assert r.papers >= 1
    assert r.degraded and r.trends == 0
    html = Path(r.html_path or "")
    assert html.exists() and "结构化索引版" in html.read_text(encoding="utf-8")
    with factory() as s:
        weekly = s.execute(select(Digest).where(Digest.digest_type == "weekly")).scalars().one()
        assert weekly.status == "degraded"
        assert "结构化论文索引版" in weekly.payload["situation_summary"]
