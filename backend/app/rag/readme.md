# 构建数据集
python backend/scripts/build_evalset.py --include NIO --per-doc 400 --out backend/data/evalset/nio-esg.jsonl
# 跑评测 全量语料做检索池（其他 4 篇当干扰项，更接近真实场景）
python backend/scripts/run_eval.py --evalset data/evalset/nio-esg.jsonl --embedder bge-m3 --chunking fixed --k 5