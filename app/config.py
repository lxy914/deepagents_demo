"""配置模块：环境变量、模型创建、MCP 服务器清单。

配置从项目根目录的 .env 文件读取（python-dotenv 自动加载，参见 .env.example）：
    OPENAI_API_KEY   必填
    OPENAI_MODEL     选填，默认 gpt-4o-mini
    OPENAI_BASE_URL  选填，走代理/中转时设置
"""

import os

from dotenv import load_dotenv
from langchain_openai import ChatOpenAI

load_dotenv()  # 加载项目根目录的 .env

# Windows 控制台默认 GBK 编码，模型输出可能包含 emoji 等无法编码的字符。
# 保留原编码（中文显示不变），但把不可编码字符降级替换，避免 print 崩溃。
import sys

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(errors="replace")


def create_chat_model(**kwargs) -> ChatOpenAI:
    """创建 ChatOpenAI 实例；三个必需环境变量缺任何一个都会报错并给出指引。"""
    required: dict[str, str | None] = {
        "OPENAI_API_KEY": os.getenv("OPENAI_API_KEY"),
        "OPENAI_MODEL": os.getenv("OPENAI_MODEL"),
        "OPENAI_BASE_URL": os.getenv("OPENAI_BASE_URL"),
    }
    missing: list[str] = [name for name, value in required.items() if not value]
    if missing:
        raise SystemExit(
            "缺少必需的环境变量: " + "、".join(missing) + "\n"
            "请在项目根目录的 .env 文件中补齐后重启服务（参见 .env.example），\n"
            "或直接设置环境变量，如: export OPENAI_API_KEY=sk-xxx"
        )
    return ChatOpenAI(
        model=required["OPENAI_MODEL"],
        api_key=required["OPENAI_API_KEY"],
        base_url=required["OPENAI_BASE_URL"],
        reasoning_effort="medium",
        **kwargs,
    )


# ---------------------------------------------------------------------------
# MCP 服务器清单：Agent 启动时自动连接，把每个服务器的工具挂进 deep agent。
# transport 支持 stdio（本地子进程）与 sse / streamable-http / websocket（远程）。
# 添加新服务器只需在这里加一项，例如：
#     "fetch": {"command": "uvx", "args": ["mcp-server-fetch"], "transport": "stdio"},
#     "docs":  {"url": "http://127.0.0.1:8001/mcp", "transport": "streamable-http"},
# ---------------------------------------------------------------------------
MCP_SERVERS: dict[str, dict] = {
    # 官方 time 服务器：提供 get_current_time / convert_time 工具（uvx 自动下载运行）
    "time": {
        "command": "uvx",
        "args": ["mcp-server-time", "--local-timezone", "Asia/Shanghai"],
        "transport": "stdio",
    },
    "docs": {
        "url": "http://mcp.xintongfund.com/mcp-servers/report-mcp", 
        "transport": "streamable-http",
        "headers": {
            "Authorization": "Bearer " + os.getenv("REPORT_TOKEN")
        }
    }
}
