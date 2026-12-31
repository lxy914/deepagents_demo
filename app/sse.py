"""SSE 模块：把 deep agent 的执行过程翻译成前端 SSE 事件。

数据流（一图看懂）：

    浏览器 ◀── SSE 事件（text / tool_call / tool_result / error / done）── sse_events()
                                                                    │
                                            agent.astream（双通道）◀─┘
                  ┌──────────────────────────────┬──────────────────────────┐
    "messages"  │ 模型逐字 token                  │ "updates"                │
                │ → text 事件（打字机）            │ → tool_call 事件（发起调用）│
                │                                │    tool_result 事件（返回） │
                  └──────────────────────────────┴──────────────────────────┘

为什么开两个通道：两者信息互补，缺一不可——
    "messages" 只有模型生成的 token（有打字机效果），但工具结果不在其中；
    "updates"  只有节点跑完后的状态增量（工具结果在这里），但模型文本是一次性的。
    model 节点的增量与 token 内容重复，因此跳过（见 _yield_node_update）。

事件协议（每条都是一行 JSON，靠 type 字段区分）：
    {"type": "text",        "content": ...}                主代理回答逐字增量（打字机）
    {"type": "tool_call",   "name": "...", "args": {...}}   模型发起工具调用（含完整参数）
    {"type": "tool_result", "name": "...", "result": ...}   工具 / 子代理返回（超长预览截断）
    {"type": "error",       "msg": "...", "code": 500}      出错（503=Agent 未初始化，500=运行异常）
    {"type": "done",        "status": "success"}           本轮成功结束
"""

import json
from collections.abc import AsyncIterator, Iterator
from typing import Any

from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage, ToolMessage
from langgraph.graph.state import CompiledStateGraph

_MODEL_NS_PREFIX = "model:"   # 主代理模型节点的命名空间前缀（判定规则见 _is_main_agent_token）


def _sse(data: dict[str, Any]) -> str:
    """把一条事件编码成 SSE 帧（data 行必须以空行结尾）。"""
    return f"data: {json.dumps(data, ensure_ascii=False)}\n\n"


def _preview(text: Any, limit: int = 200) -> str:
    """长文本预览：压成单行并截断，防止日志窗口被刷屏。"""
    text = str(text).replace("\n", " ")
    return text if len(text) <= limit else text[:limit] + "…"


def _is_main_agent_token(meta: dict) -> bool:
    """判断一个 token 片段是否属于主代理（而不是 task 子代理内部）。

    实测命名空间规则：
        主代理 model 节点   → "model:<uuid>"
        task 子代理内部     → 嵌套更深，形如 "tools:<uuid>:model:<uuid>"
    因此命名空间不以 "model:" 开头的 token 一律来自子代理，静默丢弃。
    """
    ns = meta.get("langgraph_checkpoint_ns") or ""
    return not ns or ns.startswith(_MODEL_NS_PREFIX)


def _yield_model_tokens(chunk: AIMessageChunk, meta: dict) -> Iterator[str]:
    """messages 通道：主代理的一个 token 片段 → text 事件。

    工具参数碎片（tool_call_chunks）的 content 恒为空字符串，
    会被下方 content 判断自然过滤；完整参数由 _yield_model_finished 统一输出。
    """
    if not _is_main_agent_token(meta):
        return
    if chunk.content:
        yield _sse({"type": "text", "content": chunk.content})


def _yield_model_finished(msg: AIMessage) -> Iterator[str]:
    """model 节点跑完：若发起了工具调用，输出带完整参数的 tool_call 事件。

    无 tool_calls（最终回答轮）时不产出事件；
    调用工具前的文字已作为 text 实时下发，直接留在回答气泡里。
    """
    if getattr(msg, "tool_calls", None):
        for tc in msg.tool_calls:
            yield _sse({"type": "tool_call", "name": tc["name"], "args": tc.get("args")})


def _yield_tool_result(msg: ToolMessage) -> Iterator[str]:
    """tools 节点跑完：把工具 / 子代理的执行结果转成 tool_result 事件。

    result 内容超过 300 字符时压成单行并截断，防止超大结果撑爆 SSE 流；
    前端按 name === "task" 把子代理派发工具的结果显示为“子代理返回”。
    """
    result = msg.content if len(str(msg.content)) <= 300 else _preview(msg.content, limit=300)
    yield _sse({"type": "tool_result", "name": msg.name, "result": result})


def _yield_node_update(update: dict[str, Any]) -> Iterator[str]:
    """updates 通道：本轮完成的每个节点 → 对应事件。

    节点按“产出什么消息”分发，不依赖节点名字符串：
        ToolMessage → 工具/子代理执行结果（tool_result）
        其他（AIMessage）→ model 节点完成，输出 tool_call（若有工具调用）
    没有消息的更新（deepagents 的中间件节点）直接跳过。
    """
    for _node, update in update.items():
        msgs = (update or {}).get("messages")
        if not msgs:
            continue
        msg = msgs[-1]
        if isinstance(msg, ToolMessage):
            yield from _yield_tool_result(msg)
        else:
            yield from _yield_model_finished(msg)


async def sse_events(agent: CompiledStateGraph | None, message: str, thread_id: str) -> AsyncIterator[str]:
    """把一轮对话翻译成 SSE 事件流（异步：MCP 工具只支持异步调用）。

    参数：
        agent:     deep agent 实例；None 表示启动失败（如未配置 API Key），
                   此时下发 error 事件做降级提示
        message:   用户这条消息
        thread_id: 会话标识，决定记忆（消息历史 + 虚拟文件）的隔离与复用

    主循环只做分发，具体翻译逻辑见各 _yield_* 函数。
    """
    if agent is None:
        yield _sse({"type": "error", "msg": "Agent 未初始化，请检查 .env 配置后重启服务", "code": 503})
        return

    config = {"configurable": {"thread_id": thread_id}}
    try:
        async for mode, payload in agent.astream(
            {"messages": [HumanMessage(content=message)]},
            config=config,
            stream_mode=["messages", "updates"],
        ):
            if mode == "messages":
                chunk, meta = payload
                for frame in _yield_model_tokens(chunk, meta):
                    yield frame
            else:  # mode == "updates"
                for frame in _yield_node_update(payload):
                    yield frame
        yield _sse({"type": "done", "status": "success"})
    except Exception as exc:  # noqa: BLE001 任何异常都转成 SSE 错误事件，不让流无提示断掉
        yield _sse({"type": "error", "msg": f"{type(exc).__name__}: {exc}", "code": 500})
