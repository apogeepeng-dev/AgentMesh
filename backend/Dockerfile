FROM python:3.12-slim

WORKDIR /app

# 只拷贝 app 源码（.dockerignore 排除 .venv/tests/缓存）
COPY app/ ./app/
COPY pyproject.toml ./

# 安装运行时依赖（与 pyproject [project].dependencies 对齐）
RUN pip install --no-cache-dir \
    "fastapi>=0.115" \
    "uvicorn[standard]>=0.30" \
    "pydantic>=2.7" \
    "pydantic-settings>=2.3" \
    "pillow>=10.0" \
    "httpx>=0.27" \
    "langgraph>=1.0" \
    "mcp>=2.0" \
    "pyjwt>=2.8" \
    "bcrypt>=4.0"

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--app-dir", "/app"]
