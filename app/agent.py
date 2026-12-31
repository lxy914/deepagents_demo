"""深度 Agent 组装模块：模型 + deepagents 内置能力 + MCP 工具。"""

from deepagents import create_deep_agent
from deepagents.backends import FilesystemBackend
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph.state import CompiledStateGraph

from app.config import create_chat_model
from app.mcp_client import load_mcp_tools
from app.shell_tool import bash_tool

SYSTEM_PROMPT = (
    "你是一个由liuxy创建的AI助手，回答保持简短、准确。"
    "执行 shell 命令请用 bash 工具（Niubash GNU bash，POSIX 语义）；"
    "本机无裸 python，跑 Python 用 uv run python。"
)


async def build_agent() -> CompiledStateGraph:
    """组装深度 Agent（异步：需加载 MCP 工具，在应用启动 lifespan 里调用一次）。

    全局唯一实例 + InMemorySaver：不同 thread_id 的会话互相隔离，
    同一 thread_id 跨请求保留记忆（消息历史 + 虚拟文件系统 files）。

    shell 能力由自定义 bash 工具提供（app/shell_tool.py，调 Niubash 的
    GNU bash，真 POSIX 语义），backend 只负责文件工具——不再用
    LocalShellBackend，避免 execute（cmd）与 bash 两个 shell 工具并存。
    """
    mcp_tools: list = await load_mcp_tools()
    return create_deep_agent(
        create_chat_model(),
        tools=[bash_tool, *mcp_tools],
        system_prompt=SYSTEM_PROMPT,
        checkpointer=InMemorySaver(),
        name="sse_chat_agent",
        backend=FilesystemBackend(root_dir=".", virtual_mode=True),
    )
