"""内容契约校验（设计文档 §12、§13.1 硬门禁第一项）。

schemas/ 目录是唯一契约源；校验失败必须显式抛出，不允许静默修补。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from jsonschema.validators import Draft202012Validator
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

from ..config import Settings, load_settings

_NAMES = ("work", "paper-brief", "digest", "delivery-result")


class ContractViolation(Exception):
    """schema 不合法：流程必须明确失败（§21 Phase 0 验收第三条）。"""

    def __init__(self, schema_name: str, errors: list[dict[str, Any]]):
        self.schema_name = schema_name
        self.errors = errors
        rendered = "; ".join(f"{e['path'] or '<root>'}: {e['message']}" for e in errors[:5])
        super().__init__(f"contract violation [{schema_name}]: {rendered}")


class ContractRegistry:
    """加载 schemas/*.schema.json 并构建 $ref 可解析的 Registry。"""

    def __init__(self, schemas_dir: Path):
        self._validators: dict[str, Draft202012Validator] = {}
        resources: dict[str, Resource] = {}
        for path in sorted(schemas_dir.glob("*.schema.json")):
            doc = json.loads(path.read_text(encoding="utf-8"))
            rid: str = doc["$id"]
            resource = Resource.from_contents(doc, default_specification=DRAFT202012)
            resources[rid] = resource
        registry = Registry().with_resources(resources.items())
        for name in _NAMES:
            path = schemas_dir / f"{name}.schema.json"
            doc = json.loads(path.read_text(encoding="utf-8"))
            self._validators[name] = Draft202012Validator(doc, registry=registry)

    def validate(self, name: str, instance: Any) -> None:
        """不合法抛 ContractViolation；合法返回 None。"""
        errors = sorted(
            self._validators[name].iter_errors(instance), key=lambda e: list(e.absolute_path)
        )
        if errors:
            raise ContractViolation(
                name,
                [
                    {"path": "/".join(map(str, e.absolute_path)), "message": e.message}
                    for e in errors
                ],
            )


_default: ContractRegistry | None = None


def contract_registry(settings: Settings | None = None) -> ContractRegistry:
    global _default
    if _default is None:
        _default = ContractRegistry((settings or load_settings()).schemas_dir)
    return _default


def validate_content(name: str, instance: Any, settings: Settings | None = None) -> None:
    """便捷入口：validate('paper-brief', obj)。"""
    contract_registry(settings).validate(name, instance)
