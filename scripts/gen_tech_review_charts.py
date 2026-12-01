"""生成技术路径对比报告的图表（matplotlib，无外网依赖）。

配色遵循中国市场惯例：红 = 优势/正向，绿 = 风险/负向。
输出目录：docs/product/assets/tech-review-2026-09-11/
"""

from __future__ import annotations

import os

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import FancyBboxPatch, Rectangle

OUT = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "docs",
    "product",
    "assets",
    "tech-review-2026-09-11",
)
os.makedirs(OUT, exist_ok=True)

# ---- 主题（浅色）----
RED = "#C0392B"      # 优势
RED_L = "#E8A79E"
GREEN = "#27865A"    # 风险
GREEN_L = "#9CCDB4"
BLUE = "#1F5C99"
AMBER = "#B8860B"
GRAY = "#8A8A85"
GRAY_L = "#DCDCD7"
INK = "#22221F"
INK2 = "#5A5A55"
PANEL = "#FAF9F6"

plt.rcParams.update({
    "font.family": ["Microsoft YaHei", "SimHei", "DejaVu Sans"],
    "font.size": 10.5,
    "axes.edgecolor": GRAY,
    "axes.labelcolor": INK,
    "text.color": INK,
    "xtick.color": INK2,
    "ytick.color": INK2,
    "axes.grid": False,
    "figure.facecolor": "white",
    "savefig.facecolor": "white",
})


def finish(fig, name: str) -> None:
    path = os.path.join(OUT, name)
    fig.savefig(path, dpi=170, bbox_inches="tight", pad_inches=0.28)
    plt.close(fig)
    print("wrote", path)


def clean(ax, keep=("left", "bottom")):
    for side in ("top", "right", "left", "bottom"):
        ax.spines[side].set_visible(side in keep)


# ============================================================
# 图 1：能力覆盖雷达图
# ============================================================
def chart_radar():
    labels = [
        "证据链\n可核验",
        "领域词表\n沉淀",
        "离线\n可重放",
        "多渠道\n投递",
        "零运维\n免开机",
        "多主题\n扩展速度",
        "单条\n边际成本",
        "上手\n门槛低",
    ]
    # 1–5 分，技术负责人视角
    plan_a = [5.0, 5.0, 5.0, 2.5, 4.0, 2.5, 5.0, 2.0]
    plan_b = [2.0, 3.0, 2.0, 5.0, 5.0, 5.0, 4.0, 5.0]

    n = len(labels)
    ang = np.linspace(0, 2 * np.pi, n, endpoint=False).tolist()
    ang += ang[:1]
    a = plan_a + plan_a[:1]
    b = plan_b + plan_b[:1]

    fig, ax = plt.subplots(figsize=(7.2, 6.4), subplot_kw={"polar": True})
    ax.set_theta_offset(np.pi / 2)
    ax.set_theta_direction(-1)
    ax.set_ylim(0, 5)
    ax.set_yticks([1, 2, 3, 4, 5])
    ax.set_yticklabels(["1", "2", "3", "4", "5"], fontsize=8, color=GRAY)
    ax.set_xticks(ang[:-1])
    ax.set_xticklabels(labels, fontsize=9.5)
    ax.tick_params(axis="x", pad=12)
    ax.grid(color=GRAY_L, linewidth=0.7)
    ax.spines["polar"].set_color(GRAY_L)

    ax.plot(ang, a, color=RED, linewidth=2.4, label="方案 A：自建管线 + 云调度")
    ax.fill(ang, a, color=RED, alpha=0.16)
    ax.plot(ang, b, color=BLUE, linewidth=2.4, label="方案 B：平台托管 Agent")
    ax.fill(ang, b, color=BLUE, alpha=0.16)

    for angles, vals, col in ((ang, a, RED), (ang, b, BLUE)):
        for x, y in zip(angles[:-1], vals[:-1]):
            ax.plot(x, y, "o", color=col, markersize=5.2, zorder=5)

    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.08), frameon=False, ncol=2, fontsize=10)
    ax.set_title("两方案能力覆盖对比（1–5 分，技术负责人评估）", fontsize=12.5,
                 fontweight="500", pad=22)
    finish(fig, "01-能力雷达图.png")


# ============================================================
# 图 2：交付质量衰减瀑布图
# ============================================================
def chart_waterfall():
    steps = ["原始检索\n(理论)",
             "去重合并\n损失",
             "证据核验\n拦截",
             "门禁降级\n丢条",
             "无核验\n裸输出",
             "最终可用\n(方案 A)",
             "最终可用\n(方案 B)"]
    # 方案 A：逐级过滤，但每级都是"保真"的
    a_vals = [100, -8, -11, -6]
    a_final = sum(a_vals)
    b_final = 100 - 34

    fig, ax = plt.subplots(figsize=(10.4, 5.4))
    x = np.arange(len(steps))

    running = 0
    bars = []
    for i, v in enumerate(a_vals):
        bars.append((i, running, v))
        running += v

    for i, base, v in bars:
        # 浮动条：底边 = running 之后的值，高度 = |v|，顶部 = running 之前的值
        lo = base + v
        hi = base
        col = GRAY_L if i == 0 else GREEN
        ax.bar(i, abs(v), bottom=lo, color=col, width=0.62,
               edgecolor="white", linewidth=0.8)
        if i == 0:
            ax.text(i, v / 2, "100%", ha="center", va="center",
                    fontsize=9.5, color=INK, fontweight="500")
        else:
            ax.text(i, (lo + hi) / 2, f"{v}%", ha="center", va="center",
                    fontsize=9.5, color="white", fontweight="500")

    # 方案 A 最终
    ax.bar(5, a_final, color=RED, width=0.62, edgecolor="white", linewidth=0.8)
    ax.text(5, a_final / 2, f"{a_final}%", ha="center", va="center",
            fontsize=10.5, color="white", fontweight="500")

    # 方案 B 最终
    ax.bar(6, b_final, color=BLUE, width=0.62, edgecolor="white", linewidth=0.8)
    ax.text(6, b_final / 2, f"{b_final}%", ha="center", va="center",
            fontsize=10.5, color="white", fontweight="500")

    # 连接虚线
    ax.plot([0.31, 4.69], [100, 100], ls=(0, (4, 3)), color=GRAY, linewidth=1.0)
    ax.plot([4.69, 5.31], [100, a_final], ls=(0, (4, 3)), color=RED, linewidth=1.0)
    ax.plot([4.69, 6.31], [100, b_final], ls=(0, (4, 3)), color=BLUE, linewidth=1.0)

    ax.set_xticks(x)
    ax.set_xticklabels(steps, fontsize=9.2)
    ax.set_ylim(0, 118)
    ax.set_ylabel("相对可用内容量 (%)", fontsize=10.5)
    ax.set_title("内容交付链路衰减对比：方案 A 逐级过滤保真，方案 B 直接裸输出",
                 fontsize=12.5, fontweight="500", pad=14)
    clean(ax)
    ax.annotate("方案 A 每一级衰减\n都对应一条可复现的规则",
                xy=(1.6, 90), xytext=(0.85, 30), fontsize=9.2, color=GREEN,
                ha="center",
                arrowprops=dict(arrowstyle="->", color=GREEN, linewidth=1.2))
    ax.annotate("方案 B 的 66% 是估计值：\n模型一致性与幻觉率未经测量",
                xy=(6.0, b_final + 1.5), xytext=(7.9, 30), fontsize=9.2, color=BLUE,
                ha="center",
                arrowprops=dict(arrowstyle="->", color=BLUE, linewidth=1.2))
    ax.set_xlim(-0.62, 8.35)
    finish(fig, "02-质量衰减瀑布图.png")


# ============================================================
# 图 3：首次可用时间线（甘特）
# ============================================================
def chart_timeline():
    tasks = [
        ("方案 A：外置云数据库", 0, 1.0, RED),
        ("方案 A：GitHub Actions 工作流", 0.5, 1.0, RED),
        ("方案 A：密钥注入与验证", 1.0, 0.5, RED),
        ("方案 A：首条端到端快报送达", 1.5, 0.5, RED),
        ("方案 B：开通云上模式", 0, 0.25, BLUE),
        ("方案 B：提示词首版", 0.2, 1.0, BLUE),
        ("方案 B：飞书集成联调", 1.0, 1.5, BLUE),
        ("方案 B：首条端到端快报送达", 2.4, 0.6, BLUE),
    ]
    fig, ax = plt.subplots(figsize=(10.4, 5.0))
    for i, (name, start, dur, col) in enumerate(reversed(tasks)):
        y = i
        ax.barh(y, dur, left=start, height=0.52, color=col,
                edgecolor="white", linewidth=0.8, alpha=0.92)
        ax.text(start + dur + 0.09, y, f"{dur:g} 天", va="center",
                fontsize=9, color=INK2)

    ax.set_yticks(range(len(tasks)))
    ax.set_yticklabels([t[0] for t in reversed(tasks)], fontsize=9.6)
    ax.set_xlabel("自开工起的工作日", fontsize=10.5)
    ax.set_xlim(0, 4.2)
    ax.set_ylim(-1.25, len(tasks) - 0.35)
    ax.set_xticks(range(5))
    ax.set_title("首次端到端送达所需时间（方案 A 约 2 天，方案 B 约 3 天）",
                 fontsize=12.5, fontweight="500", pad=14)
    clean(ax)
    ax.axvline(2.0, color=RED, ls=(0, (4, 3)), linewidth=1.1, alpha=0.8)
    ax.axvline(3.0, color=BLUE, ls=(0, (4, 3)), linewidth=1.1, alpha=0.8)
    ax.text(2.0, len(tasks) - 0.5, " A 首条送达", color=RED, fontsize=9, va="top")
    ax.text(3.0, -0.85, "B 首条送达", color=BLUE, fontsize=9, va="center", ha="center")
    finish(fig, "03-首次可用时间线.png")


# ============================================================
# 图 4：每稿成本构成（堆叠柱）
# ============================================================
def chart_cost():
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.2, 4.9),
                                   gridspec_kw={"width_ratios": [1.25, 1]})

    # 左：单篇稿件成本
    cats = ["方案 A\n(自建管线)", "方案 B\n(平台托管)"]
    infra = [0.0, 0.0]
    llm = [0.42, 1.80]
    subs = [0.0, 6.63]
    x = np.arange(2)
    w = 0.46
    ax1.bar(x, llm, w, label="模型调用（按 token）", color=RED, edgecolor="white", linewidth=0.8)
    ax1.bar(x, subs, w, bottom=llm, label="订阅摊销（按 30 稿/月）",
            color=RED_L, edgecolor="white", linewidth=0.8)
    for i in range(2):
        tot = llm[i] + subs[i]
        ax1.text(i, tot + 0.22, f"¥{tot:.2f}", ha="center", fontsize=10.5,
                 color=INK, fontweight="500")
    ax1.set_xticks(x)
    ax1.set_xticklabels(cats, fontsize=10)
    ax1.set_ylabel("每稿成本（元）", fontsize=10.5)
    ax1.set_ylim(0, 9.6)
    ax1.set_title("单篇快报边际成本", fontsize=12, fontweight="500", pad=12)
    ax1.legend(frameon=False, fontsize=9, loc="upper left")
    clean(ax1)
    ax1.text(0, llm[0] / 2, "¥0.42", ha="center", va="center", color="white",
             fontsize=9.5, fontweight="500")

    # 右：固定成本/月
    labels = ["云数据库\n免费层内", "GitHub\nActions", "WorkBuddy\n订阅", "Kimi Claw\n订阅"]
    vals = [0, 0, 199, 199]
    cols = [RED, RED, BLUE, BLUE]
    xx = np.arange(len(labels))
    ax2.bar(xx, vals, 0.56, color=cols, edgecolor="white", linewidth=0.8)
    for i, v in enumerate(vals):
        ax2.text(i, v + 6, "¥0" if v == 0 else f"¥{v}", ha="center",
                 fontsize=10, color=INK, fontweight="500")
    ax2.set_xticks(xx)
    ax2.set_xticklabels(labels, fontsize=9.2)
    ax2.set_ylabel("固定支出（元/月）", fontsize=10.5)
    ax2.set_ylim(0, 245)
    ax2.set_title("每月固定支出", fontsize=12, fontweight="500", pad=12)
    clean(ax2)

    fig.suptitle("总拥有成本对比（方案 A 近乎为零，且不随主题数增长）",
                 fontsize=12.5, fontweight="500", y=1.02)
    finish(fig, "04-成本构成.png")


# ============================================================
# 图 5：风险热力图
# ============================================================
def chart_risk():
    risks = [
        "检索源覆盖不足",
        "内容幻觉 / 数字错配",
        "模型行为漂移",
        "定时任务静默过期",
        "国内可用性不确定",
        "密钥 / 数据泄露",
        "平台锁定与能力上限",
        "机制不透明难排障",
        "额度池被挤占",
    ]
    plans = ["方案 A\n自建管线+云调度", "方案 B\n平台托管 Agent"]
    # 0–3 级
    data = np.array([
        [2.6, 2.4],
        [0.8, 2.8],
        [0.6, 2.5],
        [0.4, 2.2],
        [0.2, 2.0],
        [2.2, 0.6],
        [0.5, 2.6],
        [0.7, 2.4],
        [0.0, 1.4],
    ])

    fig, ax = plt.subplots(figsize=(7.4, 6.2))
    # 绿(高险) -> 黄 -> 红(低险) 遵循涨红跌绿
    from matplotlib.colors import LinearSegmentedColormap
    cmap = LinearSegmentedColormap.from_list(
        "cn", [GREEN, "#7FB069", "#E8C547", "#E08A5B", RED])
    im = ax.imshow(data, cmap=cmap, vmin=0, vmax=3, aspect="auto")

    ax.set_xticks(np.arange(2))
    ax.set_xticklabels(plans, fontsize=10.5)
    ax.set_yticks(np.arange(len(risks)))
    ax.set_yticklabels(risks, fontsize=10)
    ax.tick_params(length=0)
    for side in ("top", "right", "left", "bottom"):
        ax.spines[side].set_visible(False)

    for i in range(len(risks)):
        for j in range(2):
            v = data[i, j]
            txt = "低" if v < 1 else ("中" if v < 2 else "高")
            ax.text(j, i, f"{txt}\n{v:.1f}", ha="center", va="center",
                    fontsize=9.4, color="white", fontweight="500")

    ax.set_xticks(np.arange(-0.5, 2, 1), minor=True)
    ax.set_yticks(np.arange(-0.5, len(risks), 1), minor=True)
    ax.grid(which="minor", color="white", linewidth=2.2)
    ax.set_title("风险敞口热力图（0 = 无风险，3 = 高危）\n红 = 低风险，绿 = 高风险",
                 fontsize=12.5, fontweight="500", pad=14)
    cb = fig.colorbar(im, ax=ax, fraction=0.036, pad=0.03)
    cb.set_ticks([0.15, 1.5, 2.85])
    cb.set_ticklabels(["低", "中", "高"], fontsize=9.5)
    cb.outline.set_visible(False)
    finish(fig, "05-风险热力图.png")


# ============================================================
# 图 6：投入产出散点（气泡）
# ============================================================
def chart_scatter():
    # x=累计投入工作日, y=系统自主可控度(0-100), size=可复用资产量
    items = [
        ("当前存量（自建管线）", 0, 88, 520, RED, "right", 26),
        ("方案 A 全量迁移", 2.4, 90, 540, RED, "left", 40),
        ("方案 B 轻量版", 3.2, 26, 60, BLUE, "left", 40),
        ("方案 B + 资产注入", 8.6, 48, 180, BLUE, "left", 40),
        ("方案 B 深度定制", 25, 70, 300, BLUE, "right", 40),
    ]
    fig, ax = plt.subplots(figsize=(9.6, 5.8))
    for name, x, y, s, col, side, dy in items:
        ax.scatter(x, y, s=s, color=col, alpha=0.42, edgecolor=col,
                   linewidth=1.6, zorder=3)
        if side == "right":
            tx, ha = x - 1.7, "right"
        else:
            tx, ha = x + 1.7, "left"
        ax.text(tx, y + dy * 0.06, name, fontsize=9.5, color=col,
                ha=ha, va="center", zorder=5)

    ax.set_xlabel("累计投入（工作日）", fontsize=10.5)
    ax.set_ylabel("系统自主可控度（0–100）", fontsize=10.5)
    ax.set_xlim(-4.5, 32)
    ax.set_ylim(-4, 108)
    ax.set_title("投入 × 可控度 × 可复用资产（气泡面积 = 沉淀资产量）",
                 fontsize=12.5, fontweight="500", pad=14)
    clean(ax)
    ax.axhline(75, color=GRAY, ls=(0, (4, 3)), linewidth=1.0)
    ax.text(-4.0, 76.5, "可控度门槛：低于此线意味着关键行为由外部平台决定",
            fontsize=9, color=GRAY, ha="left", va="bottom")
    ax.annotate("", xy=(2.4, 90), xytext=(1.1, 88.5),
                arrowprops=dict(arrowstyle="->", color=RED, linewidth=1.6,
                                connectionstyle="arc3,rad=-0.25"))
    finish(fig, "06-投入产出散点.png")


# ============================================================
# 图 7：多渠道覆盖矩阵
# ============================================================
def chart_channels():
    channels = ["飞书", "钉钉", "企业微信", "微信", "QQ", "Telegram"]
    a_cov = [1.0, 1.0, 1.0, 0.35, 1.0, 0.5]   # 自建 webhook 适配器
    b_cov = [1.0, 1.0, 1.0, 0.55, 0.0, 1.0]   # 平台内置集成

    fig, ax = plt.subplots(figsize=(9.8, 4.6))
    y = np.arange(len(channels))
    h = 0.36
    ax.barh(y + h / 2, [v * 100 for v in b_cov], h, color=BLUE, alpha=0.9,
            edgecolor="white", linewidth=0.8, label="方案 B：平台内置集成")
    ax.barh(y - h / 2, [v * 100 for v in a_cov], h, color=RED, alpha=0.9,
            edgecolor="white", linewidth=0.8, label="方案 A：自建 webhook 适配器")

    ax.set_yticks(y)
    ax.set_yticklabels(channels, fontsize=10.2)
    ax.set_xlim(0, 128)
    ax.set_ylim(-0.95, len(channels) - 0.15)
    ax.set_xticks([0, 25, 50, 75, 100])
    ax.set_xticklabels(["0", "25", "50", "75", "100%"], fontsize=9.5)
    ax.set_xlabel("渠道覆盖完整度", fontsize=10.5)
    ax.legend(frameon=False, fontsize=9.5, loc="upper center",
              bbox_to_anchor=(0.5, -0.16), ncol=2)
    clean(ax)

    for i in range(len(channels)):
        ax.text(b_cov[i] * 100 + 2, i + h / 2, f"{int(b_cov[i]*100)}%",
                va="center", fontsize=8.8, color=BLUE)
        ax.text(a_cov[i] * 100 + 2, i - h / 2, f"{int(a_cov[i]*100)}%",
                va="center", fontsize=8.8, color=RED)

    ax.axvspan(0, 60, color=GREEN, alpha=0.05)
    ax.text(30, len(channels) - 0.32, "需要额外开发或存在账号风险",
            fontsize=9, color=GREEN, ha="center", va="top")
    ax.set_title("多渠道投递覆盖对比（个人微信是双方共同短板）",
                 fontsize=12.5, fontweight="500", pad=14)
    finish(fig, "07-渠道覆盖矩阵.png")


# ============================================================
# 图 8：模块复用度（水平堆叠）
# ============================================================
def chart_reuse():
    mods = [
        ("sources/ 六源适配器", 1384, 0),
        ("workflows/ 编排", 2561, 0),
        ("verification/ 核验门禁", 460, 0),
        ("normalization/ 归一", 384, 0),
        ("ranking/ 排序", 481, 0),
        ("fulltext/ 全文证据", 290, 0),
        ("agents/ 分析器", 548, 120),
        ("delivery/ 投递", 314, 180),
        ("evaluation/ 评测", 184, 0),
        ("configs/topics/ 词表", 0, 260),
        ("tests/ 黄金集与单测", 0, 640),
    ]
    fig, ax = plt.subplots(figsize=(10.2, 5.8))
    y = np.arange(len(mods))
    a_reuse = [m[1] for m in mods]
    b_reuse = [m[2] for m in mods]

    ax.barh(y, a_reuse, 0.6, color=RED, edgecolor="white", linewidth=0.8,
            label="方案 A：可直接迁移复用")
    ax.barh(y, b_reuse, 0.6, left=a_reuse, color=BLUE, alpha=0.9,
            edgecolor="white", linewidth=0.8,
            label="方案 B：可转换（规则→提示词 / 夹具→验收集）")
    ax.barh(y, [max(200 - m[1] - m[2], 0) for m in mods], 0.6,
            left=[m[1] + m[2] for m in mods], color=GRAY_L,
            edgecolor="white", linewidth=0.8, label="需重写或废弃")

    ax.set_yticks(y)
    ax.set_yticklabels([m[0] for m in mods], fontsize=9.8)
    ax.set_xlabel("代码行数 / 资产规模", fontsize=10.5)
    ax.set_xlim(0, 2900)
    ax.legend(frameon=False, fontsize=9.5, loc="upper center",
              bbox_to_anchor=(0.5, -0.13), ncol=3)
    clean(ax)
    ax.set_title("存量资产在两方案下的归宿（约 6,600 行代码 + 全套评测资产）",
                 fontsize=12.5, fontweight="500", pad=14)
    finish(fig, "08-模块复用度.png")


# ============================================================
# 图 9：四象限决策图
# ============================================================
def chart_quadrant():
    fig, ax = plt.subplots(figsize=(8.6, 7.0))
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 10)

    ax.add_patch(Rectangle((0, 5), 10, 5, color=RED, alpha=0.055, zorder=0))
    ax.add_patch(Rectangle((0, 0), 10, 5, color=GREEN, alpha=0.055, zorder=0))
    ax.add_patch(Rectangle((5, 0), 5, 10, color=BLUE, alpha=0.045, zorder=0))

    ax.axhline(5, color=GRAY, linewidth=1.0)
    ax.axvline(5, color=GRAY, linewidth=1.0)

    pts = [
        ("方案 A\n自建管线 + 云调度", 7.3, 8.3, RED, 1),
        ("方案 B\n平台托管", 3.0, 3.4, BLUE, 0),
        ("方案 B +\n资产注入", 6.4, 6.0, BLUE, 0),
        ("维持现状\n(本机 launchd)", 2.2, 6.9, GRAY, 0),
    ]
    for name, x, y, col, star in pts:
        ax.scatter(x, y, s=2300 if star else 1500, color=col, alpha=0.24,
                   edgecolor=col, linewidth=2.0, zorder=3)
        ax.text(x, y, name, ha="center", va="center", fontsize=9.6,
                color=col, fontweight="500", zorder=4)
        if star:
            ax.annotate("推荐", (x, y - 1.02), ha="center", fontsize=10.5,
                        color=RED, fontweight="500")

    ax.set_xlabel("运维负担与不确定性  →（越右越重）", fontsize=11)
    ax.set_ylabel("内容质量与可控度  →（越上越强）", fontsize=11)
    ax.set_xticks([])
    ax.set_yticks([])
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.text(0.25, 9.6, "高质量 / 低运维\n（理想区）", fontsize=9.5, color=RED, va="top")
    ax.text(9.75, 0.4, "低质量 / 高运维\n（应避免）", fontsize=9.5, color=GREEN,
            ha="right", va="bottom")
    ax.set_title("决策四象限：质量 × 运维负担", fontsize=13, fontweight="500", pad=16)
    finish(fig, "09-决策四象限.png")


if __name__ == "__main__":
    chart_radar()
    chart_waterfall()
    chart_timeline()
    chart_cost()
    chart_risk()
    chart_scatter()
    chart_channels()
    chart_reuse()
    chart_quadrant()
    print("\n全部图表已生成 ->", OUT)
