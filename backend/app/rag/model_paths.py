"""本地模型路径解析：让 bge-m3 / reranker 在**离线或内网**环境也能加载。

问题（实测）：把 repo id（``BAAI/bge-m3``）直接交给 ``SentenceTransformer`` /
``CrossEncoder`` 时，sentence-transformers 的部分子加载路径（如
``AutoProcessor.from_pretrained``）会回连 HuggingFace Hub。本机网络不可达 hub 时，
报的却是一个毫不相干的错误：

    ValueError: Unrecognized processing class in BAAI/bge-m3.
    Can't instantiate a processor, a tokenizer, ...

而权重与 tokenizer 其实**都已在本地缓存里**（实测用本地 snapshot 路径加载一切正常）。
这个错误极具误导性——看起来像"模型仓库缺文件"，实际是"想联网但连不上"。

修法：加载前先尝试把 repo id 解析成**本地 snapshot 目录**（``local_files_only=True``），
解析成功就直接用本地路径，彻底不碰网络；解析失败（确实没缓存）才回退到 repo id
让它去下载。对产品而言这也正是想要的行为：离线部署不该依赖 hub 可用。
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

logger = logging.getLogger(__name__)


def resolve_local_model_path(model_name: str, cache_dir: str | None = None) -> str | None:
    """把 repo id 换成已缓存的本地目录；没有缓存则返回 ``None``。

    ``model_name`` 本身是本地路径时原样返回——方便调用方显式指定。

    注意：**不能用"含有 ``/``"来判断是不是路径**。repo id 也带 ``/``
    （``BAAI/bge-m3``），而 Windows 的 ``os.path.altsep`` 正是 ``/``，
    这么写会把所有 repo id 都误判成本地路径，等于没修。
    改用"目录是否存在 / 是否绝对路径"。
    """
    if os.path.isabs(model_name) or Path(model_name).exists():
        return model_name
    try:
        from huggingface_hub import snapshot_download
    except ImportError:  # pragma: no cover - sentence-transformers 会带这个依赖
        return None
    try:
        return snapshot_download(
            model_name, cache_dir=cache_dir, local_files_only=True
        )
    except Exception:
        # 没缓存（或缓存结构异常）：交给上层用 repo id 走正常下载流程
        logger.info("本地未缓存模型 %s，将尝试在线加载", model_name)
        return None


def load_target(model_name: str, cache_dir: str | None = None) -> str:
    """加载目标：优先本地 snapshot 路径，其次原 repo id。"""
    return resolve_local_model_path(model_name, cache_dir) or model_name
