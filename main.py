"""FastAPI + Deep Agents + MCP + 网页 SSE 聊天服务

运行：
    uv run main.py          # 启动服务，浏览器打开 http://127.0.0.1:8000

接口：
    GET  /                                        聊天网页（index.html）
    POST /chat/sse                                SSE 流式对话（JSON：message/thread_id）

模块划分：
    app/config.py      配置：.env、模型创建、MCP 服务器清单
    app/mcp_client.py  MCP 接入：把 MCP 服务器的工具转换成 LangChain 工具
    app/agent.py       深度 Agent 组装（deepagents）
    app/sse.py         SSE 事件流：agent.stream → token/thinking/step/done 事件
    app/routes.py      HTTP 路由

需要配置 OPENAI_API_KEY（参见 .env / .env.example）。
"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.agent import build_agent
from app.routes import router

# 配置 root logger：uvicorn 只配置自己的日志器，我们模块（app.*）的
# INFO 日志（如 "MCP 工具加载成功"）需要这一行才能在控制台显示。
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """应用启动时组装 Agent（异步加载 MCP 工具）。

    未配置必需的环境变量（OPENAI_API_KEY / OPENAI_MODEL / OPENAI_BASE_URL）
    时服务仍然启动，请求时会返回错误事件，方便先起服务再看配置问题。
    """
    try:
        app.state.agent = await build_agent()
    except SystemExit as exc:  # create_chat_model 缺少必需环境变量时抛出
        app.state.agent = None
        app.state.startup_error = str(exc)
    yield


app = FastAPI(title="Deep Agents MCP Chat", lifespan=lifespan)
app.include_router(router)
# 前端依赖（如 @microsoft/fetch-event-source 的本地副本）从 /static 提供
app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000)
