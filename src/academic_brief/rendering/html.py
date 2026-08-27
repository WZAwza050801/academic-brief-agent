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

    def _render(self, digest: dict, template_name: str, allowed: tuple[str, ...]) -> str:
        if digest.get("digest_type") not in allowed:
            raise RenderError(
                f"expected {'/'.join(allowed)} digest, got {digest.get('digest_type')!r}"
            )
        try:
            template = self._env.get_template(template_name)
        except jinja2.TemplateNotFound as exc:
            raise RenderError(f"template missing: {exc}") from exc
        try:
            return template.render(digest=digest)
        except jinja2.TemplateError as exc:
            raise RenderError(f"template error: {exc}") from exc

    def render_daily(self, digest: dict) -> str:
        """日报与重大提醒共用同一版式（同构的 items 渲染）。"""
        return self._render(digest, "daily.html.j2", ("daily", "major_alert"))

    def render_weekly(self, digest: dict) -> str:
        """周报版式（§12.3 结构 + 打印 CSS）。"""
        return self._render(digest, "weekly.html.j2", ("weekly",))

    def write_weekly(self, digest: dict, out_path: Path) -> Path:
        html = self.render_weekly(digest)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(html, encoding="utf-8")
        return out_path

    def write_daily(self, digest: dict, out_path: Path) -> Path:
        html = self.render_daily(digest)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(html, encoding="utf-8")
        return out_path
