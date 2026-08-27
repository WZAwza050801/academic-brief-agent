"""HTML 渲染器（Epic G3，设计文档 §12.5 DigestRenderer）。

确定性渲染：同一 Digest 对象 + 同一模板版本 → 字节级相同输出（便于回归测试）。
"""

from __future__ import annotations

from pathlib import Path

import jinja2
from jinja2 import StrictUndefined

from ..config import Settings, load_settings


class RenderError(Exception):
    pass


class HtmlRenderer:
    """渲染 digest.schema.json 校验通过的对象；模板缺失/变量缺失显式失败。"""

    def __init__(self, settings: Settings | None = None):
        s = settings or load_settings()
        self._env = jinja2.Environment(
            loader=jinja2.FileSystemLoader(str(s.templates_dir)),
            undefined=StrictUndefined,
            autoescape=True,
            keep_trailing_newline=True,
        )
        self._template_version = s.provenance["template_version"]

    @property
    def template_version(self) -> str:
        return self._template_version

    def render_daily(self, digest: dict) -> str:
        """日报与重大提醒共用同一版式（同构的 items 渲染）。"""
        if digest.get("digest_type") not in ("daily", "major_alert"):
            raise RenderError(
                f"expected daily/major_alert digest, got {digest.get('digest_type')!r}"
            )
        try:
            template = self._env.get_template("daily.html.j2")
        except jinja2.TemplateNotFound as exc:
            raise RenderError(f"template missing: {exc}") from exc
        try:
            return template.render(digest=digest)
        except jinja2.TemplateError as exc:
            raise RenderError(f"template error: {exc}") from exc

    def write_daily(self, digest: dict, out_path: Path) -> Path:
        html = self.render_daily(digest)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(html, encoding="utf-8")
        return out_path
