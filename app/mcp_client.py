"""MCP 接入模块：把 MCP 服务器的工具转换成 LangChain 工具。"""

import logging

from langchain_core.tools import BaseTool
from langchain_mcp_adapters.client import MultiServerMCPClient

from app.config import MCP_SERVERS

logger = logging.getLogger(__name__)


async def load_mcp_tools() -> list[BaseTool]:
    """连接 MCP_SERVERS 里配置的所有服务器，返回它们的工具列表。

    使用持久连接模式：构造 MultiServerMCPClient 后 await get_tools()，
    会话保持打开，Agent 生命周期内可反复调用这些工具。

    任一服务器连接失败只记录警告并降级为空列表，不阻断 Agent 启动
    （deepagents 的内置工具仍然可用）。
    """
    if not MCP_SERVERS:
        return []
    try:
        client = MultiServerMCPClient(MCP_SERVERS)
        tools = await client.get_tools()
        for tool in tools:
            logger.info("MCP 工具加载成功: %s - %s", tool.name, tool.description)
        return list(tools)
    except Exception as exc:  # noqa: BLE001 单个 MCP 服务器故障不应拖垮整个服务
        logger.warning("MCP 工具加载失败，Agent 将以无 MCP 工具运行: %s", exc)
        return []
