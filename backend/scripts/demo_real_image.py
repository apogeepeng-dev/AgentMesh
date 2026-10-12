"""Demo：真实图像生成 + 真实像素 Critic 自检闭环。

链路：HTTPImageProvider（默认 pollinations，免 key）生成真实图片 →
启发式 Critic 解码分析真实像素（尺寸/亮度/色彩）→ 未通过则按建议 refine 重新生成。

运行：cd backend && .venv/Scripts/python -m scripts.demo_real_image
输出：backend/artifacts/demo_real_image_*.jpg
"""

from __future__ import annotations

import asyncio
from pathlib import Path

from app.agents.image_critic import evaluate_image
from app.operators.http_image_provider import create_image_provider

ARTIFACTS = Path(__file__).resolve().parents[1] / "artifacts"
MAX_ROUNDS = 3


async def main() -> None:
    print("=== Demo：真实图像生成 + Critic 自检闭环 ===\n")
    provider = create_image_provider()
    print(f"[Provider] backend={provider.backend} size={provider.size}")

    prompt = "赛博朋克风格的机械猫，霓虹灯光"
    verdict = None
    try:
        for round_no in range(1, MAX_ROUNDS + 1):
            print(f"\n--- 第 {round_no} 轮：生成「{prompt}」---")
            image_bytes = await provider.generate(prompt)
            print(f"[生成] 收到 {len(image_bytes)} 字节")

            verdict = evaluate_image(image_bytes)
            print(
                f"[Critic] score={verdict.score} passed={verdict.passed} "
                f"{verdict.width}x{verdict.height} 亮度={verdict.brightness} "
                f"色彩={verdict.colorfulness}"
            )
            print(f"[Critic] 建议: {verdict.suggestions}")

            ARTIFACTS.mkdir(exist_ok=True)
            (ARTIFACTS / f"demo_real_image_{round_no}.jpg").write_bytes(image_bytes)
            print(f"[保存] artifacts/demo_real_image_{round_no}.jpg")

            if verdict.passed:
                print("\n=== 闭环完成：图片通过 Critic 自检 ===")
                return
            prompt = f"{prompt}，画面更明亮、色彩更丰富、细节更清晰"
        print(f"\n=== 达到 {MAX_ROUNDS} 轮上限，最终 score={verdict.score} ===")
    finally:
        await provider.close()


if __name__ == "__main__":
    asyncio.run(main())
