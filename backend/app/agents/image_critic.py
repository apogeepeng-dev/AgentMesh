"""启发式图像 Critic（真实像素分析，无 VLM 也可用）。

与 ``agents/critic.py``（VLM 评分）互补：这里不依赖任何视觉模型，直接解码图片
字节做真实分析——合法性、尺寸、亮度、对比度、色彩丰富度，输出结构化评分与改进建议。
在未配置视觉模型 key 时，可当作图像自检闭环的"真实评审器"使用。
"""

from __future__ import annotations

import io
from dataclasses import dataclass, field

from PIL import Image, ImageStat

# 各维度满分（加权），decode 为硬门槛
_DECODE_WEIGHT = 0.30
_SIZE_WEIGHT = 0.25
_BRIGHTNESS_WEIGHT = 0.25
_COLOR_WEIGHT = 0.20
_PASS_THRESHOLD = 0.70

MIN_DIMENSION = 128  # 低于此尺寸判定为过于粗糙
BRIGHTNESS_MIN, BRIGHTNESS_MAX = 40.0, 215.0  # 平均亮度合理区间（0-255）
MIN_SATURATION = 0.08  # 平均饱和度下限（0-1）


@dataclass
class ImageCriticResult:
    """启发式评分的结构化结论。"""

    passed: bool
    score: float
    width: int = 0
    height: int = 0
    brightness: float = 0.0
    colorfulness: float = 0.0
    suggestions: str = ""
    #: **客观缺陷**（无法解码 / 尺寸过小 / 过黑过白）。
    #: 与"风格问题"（饱和度低、对比度一般）区分开：只有客观缺陷才值得**重做图片**，
    #: 风格偏好不该触发 refine——重做一次要真花钱、真等时间，
    #: 而且"黑白极简风"也是合法作品（用它做重做条件会无限重试）。
    defects: list[str] = field(default_factory=list)

    @property
    def hard_fail(self) -> bool:
        """是否属于"必须重做"的失败（客观缺陷）。"""
        return bool(self.defects)


def evaluate_image(image_bytes: bytes) -> ImageCriticResult:
    """解码并分析图片字节，返回评分结论。"""
    try:
        img = Image.open(io.BytesIO(image_bytes))
        img.load()
    except Exception:
        return ImageCriticResult(
            passed=False,
            score=0.0,
            suggestions="图像无法解码，不是有效的图片文件",
            defects=["图像无法解码"],
        )

    img = img.convert("RGB")
    width, height = img.size
    stat = ImageStat.Stat(img)
    brightness = sum(stat.mean) / 3.0  # 平均亮度 0-255
    contrast = sum(stat.stddev) / 3.0  # 平均通道标准差（对比度）

    hsv = ImageStat.Stat(img.convert("HSV"))
    saturation = hsv.mean[1] / 255.0  # 平均饱和度 0-1

    score = 0.0
    problems: list[str] = []
    defects: list[str] = []

    # 1. 合法性 + 尺寸（尺寸过小属于客观缺陷：图根本不可用）
    min_side = min(width, height)
    if min_side >= MIN_DIMENSION:
        score += _SIZE_WEIGHT
    else:
        message = f"尺寸过小（{width}x{height}，建议 ≥{MIN_DIMENSION}px）"
        problems.append(message)
        defects.append(message)
        score += _SIZE_WEIGHT * (min_side / MIN_DIMENSION)

    # 2. 亮度（过黑/过白属于客观缺陷；偏暗偏亮只是风格，不算）
    if BRIGHTNESS_MIN <= brightness <= BRIGHTNESS_MAX:
        score += _BRIGHTNESS_WEIGHT
    else:
        message = (
            f"亮度异常（均值 {brightness:.0f}，建议 "
            f"{BRIGHTNESS_MIN:.0f}-{BRIGHTNESS_MAX:.0f}）"
        )
        problems.append(message)
        if brightness < 8 or brightness > 247:
            defects.append(message)  # 近乎全黑/全白：一定是坏了
        near = max(
            BRIGHTNESS_MIN / max(brightness, 1e-6),
            min(brightness / BRIGHTNESS_MAX, 1.0),
        )
        score += _BRIGHTNESS_WEIGHT * min(near, 1.0)

    # 3. 色彩丰富度（饱和度 + 对比度）——**风格判断，不是缺陷**
    colorfulness = saturation + min(contrast / 255.0, 1.0) / 2.0  # 0-1.5，归一化
    color_score = min(colorfulness / 0.6, 1.0)  # 饱和度/对比度综合阈值
    score += _COLOR_WEIGHT * color_score
    if saturation < MIN_SATURATION:
        problems.append("色彩过于单一（低饱和度）")

    # decode 通过即给满分（硬门槛已在 try 处理）
    score += _DECODE_WEIGHT

    passed = score >= _PASS_THRESHOLD and not problems
    suggestion = (
        "整体合格"
        if passed
        else ("；".join(problems) or f"综合评分不足（{score:.2f}）")
    )
    return ImageCriticResult(
        passed=passed,
        score=round(score, 3),
        width=width,
        height=height,
        brightness=round(brightness, 1),
        colorfulness=round(colorfulness, 3),
        suggestions=suggestion,
        defects=defects,
    )
