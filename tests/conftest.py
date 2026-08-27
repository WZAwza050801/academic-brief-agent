"""pytest 共享夹具。单测不触网、不依赖数据库（§5.2：CI 不依赖实时外网）。"""

from __future__ import annotations

import pytest

from academic_brief.config import Settings
from academic_brief.schemas.validation import ContractRegistry


@pytest.fixture()
def settings() -> Settings:
    return Settings()


@pytest.fixture()
def contracts() -> ContractRegistry:
    return ContractRegistry(Settings().schemas_dir)


@pytest.fixture()
def valid_brief() -> dict:
    return {
        "paper_id": "00000000-0000-0000-0000-000000000001",
        "title": "A Verified Paper",
        "title_zh": None,
        "publication_status": "peer_reviewed",
        "topics": ["ai_rna_splicing"],
        "one_sentence": "一句话说明。",
        "why_now": None,
        "problem": "问题",
        "method": "方法",
        "data_and_evaluation": "数据",
        "main_findings": [],
        "limitations": [],
        "community_signals": [],
        "confidence": "medium",
        "evidence_refs": [],
        "links": {
            "doi_url": "https://doi.org/10.1/x",
            "pdf_url": None,
            "code_url": None,
            "dataset_url": None,
        },
    }
