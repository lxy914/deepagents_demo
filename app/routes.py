"""HTTP 路由模块：聊天页与 SSE 接口。"""

from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, StreamingResponse
from langgraph.graph.state import CompiledStateGraph
from pydantic import BaseModel, Field

from app.sse import sse_events

router = APIRouter()
_INDEX = Path(__file__).resolve().parent.parent / "index.html"

# 单条消息长度上限。POST body 本身没有 GET 查询串的 ~8KB 限制，
# 这个上限只是为了防滥用。
_MAX_MESSAGE_CHARS = 50_000


class ChatRequest(BaseModel):
    """POST /chat/sse 的 JSON 请求体。"""

    message: str = Field(min_length=1, max_length=_MAX_MESSAGE_CHARS, description="用户消息，支持长文本")
    thread_id: str = Field(default="default", max_length=128, description="会话标识，同 thread_id 共享记忆")


@router.get("/")
def index() -> FileResponse:
    """聊天网页。"""
    return FileResponse(_INDEX)


@router.post("/chat/sse")
def chat_sse(req: ChatRequest, request: Request) -> StreamingResponse:
    """SSE 流式对话（POST + JSON body）。
    Agent 在应用启动时创建并挂在 app.state 上；同一 thread_id 共享
    消息历史与虚拟文件系统，不同 thread_id 互相隔离。
    """
    agent: CompiledStateGraph | None = getattr(request.app.state, "agent", None)
    return StreamingResponse(
        sse_events(agent, req.message, req.thread_id),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
