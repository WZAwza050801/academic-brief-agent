"""渲染器测试：确定性 + 错误显式（Epic G3）。"""

from __future__ import annotations

import uuid

import pytest

from academic_brief.rendering.html import HtmlRenderer, RenderError
from academic_brief.workflows.phase0_smoke import assemble_digest


class _W:
    id = uuid.uuid4()
    title = "Render Test"
    canonical_doi = "10.1/render"
    peer_review_status = "peer_reviewed"


def _digest(settings, brief):
    return assemble_digest([(_W(), brief, "featured")], settings, str(uuid.uuid4()))


def test_render_is_deterministic(settings, valid_brief):
    r = HtmlRenderer(settings)
    d = _digest(settings, valid_brief)
    assert r.render_daily(d) == r.render_daily(d)


def test_render_contains_title_and_notice(settings, valid_brief):
    html = HtmlRenderer(settings).render_daily(_digest(settings, valid_brief))
    assert "A Verified Paper" in html
    assert "自动" in html  # 自动生成声明（§13.3）
    assert "未经同行评审" in html


def test_render_rejects_wrong_type(settings, valid_brief):
    d = _digest(settings, valid_brief)
    d["digest_type"] = "weekly"  # 渲染器只吃通过契约的 daily
    with pytest.raises(RenderError):
        HtmlRenderer(settings).render_daily(d)
