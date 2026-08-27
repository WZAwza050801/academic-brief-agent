"""专题预筛评测 runner：跑黄金集并打印/保存报告。

用法：uv run python scripts/eval_topics.py [--write]
--write 把报告存到 local_output/topic_eval_<date>.md（不提交仓库）。
"""

from __future__ import annotations

import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from academic_brief.config import load_settings
from academic_brief.evaluation.topic_eval import evaluate_packs


def main() -> int:
    report = evaluate_packs()
    text = report.render_text()
    print(text)
    if "--write" in sys.argv:
        out_dir = load_settings().output_dir
        out_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
        out = out_dir / f"topic_eval_{stamp}.md"
        out.write_text(f"```\n{text}\n```\n", encoding="utf-8")
        print(f"\nsaved: {out}")
    # v1 发布门槛（§16.3）：macro F1 ≥ 0.85，P@10 ≥ 0.80（黄金种子集口径）
    ok = report.macro_f1 >= 0.85 and all(
        (m.precision_at_10 or 0) >= 0.80 for m in report.metrics.values()
    )
    print(f"\n§16.3 门槛（种子集口径）: {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
