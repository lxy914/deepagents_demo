# LangGraph Demo：FastAPI + Deep Agents + MCP + 网页 SSE 聊天

基于 **deepagents**（LangChain 官方深度 Agent 框架，规划 / 虚拟文件系统 / 子代理开箱即用）+ **FastAPI** + **MCP** 的模块化网页流式聊天服务。

## 运行

```bash
uv sync                                              # 安装依赖
cp .env.example .env                                 # 然后在 .env 中填写 OPENAI_API_KEY
uv run main.py                                       # 启动服务
# 浏览器打开 http://127.0.0.1:8000
```

## 文件结构

```
main.py            入口：FastAPI 应用 + uvicorn 启动
app/
  config.py        配置：.env、模型创建、MCP 服务器清单（MCP_SERVERS）
  mcp_client.py    MCP 接入：MCP 服务器工具 → LangChain 工具
  agent.py         深度 Agent 组装（deepagents + MCP 工具）
  sse.py           SSE 事件流（agent.stream → token/thinking/step/done）
  routes.py        HTTP 路由（聊天页、/chat/sse）
index.html         网页聊天界面（前端用 @microsoft/fetch-event-source，本地副本在 static/）
static/
  fetch-event-source.mjs   POST SSE 客户端库（jsdelivr 打包的 ESM 单文件）
.env.example       环境变量模板（复制为 .env 并填写；.env 已被 gitignore）
```

## 工作原理

```
浏览器 fetch(POST /chat/sse) ──JSON body（无长度限制）──▶ FastAPI
     ▲                                                            │
     │ SSE: token / thinking / step / error / done                    │ agent.astream(
     │                                                            │   stream_mode=["messages","updates"])
     └──────────────────────────── deep agent（规划/文件/子代理）◀──┘
```

- **双流通道**：`messages` 模式产出主代理回答的逐字 token（`token` 事件），子代理内部 token 被过滤；`updates` 模式产出工具调用、子代理返回等步骤（`step` 事件，灰色小字日志）。
- **长文本支持**：接口为 `POST /chat/sse`（JSON body），没有 GET 查询串的 ~8KB 限制；前端用 fetch + ReadableStream 手动解析 SSE 帧（EventSource 只支持 GET）。
- **多轮记忆**：全局唯一 agent + `InMemorySaver`，浏览器为每次刷新生成新 `thread_id`；同一 `thread_id` 的消息历史与虚拟文件系统（`files`）跨请求保留。
- **deepagents 内置能力**：`write_todos` 规划、`ls/read_file/write_file/edit_file/glob/grep` 虚拟文件系统、`task` 子代理（自动附带 general-purpose）。

## 接入 MCP

Agent 启动时会自动连接 `app/config.py` 中 `MCP_SERVERS` 里配置的 MCP 服务器，把它们的工具与内置工具合并挂进 deep agent。当前示例接入官方 **time 服务器**（`uvx mcp-server-time`，提供 `get_current_time` / `convert_time`）——在聊天页问一句“现在几点了”就能看到模型调用 MCP 工具。

添加新服务器只需在 `MCP_SERVERS` 加一项，支持 stdio（本地子进程）与 sse / streamable-http / websocket（远程）：

```python
MCP_SERVERS = {
    "time":  {"command": "uvx", "args": ["mcp-server-time"], "transport": "stdio"},
    "fetch": {"command": "uvx", "args": ["mcp-server-fetch"], "transport": "stdio"},
    "remote": {"url": "http://127.0.0.1:8001/mcp", "transport": "streamable-http"},
}
```

MCP 服务器连接失败只降级（Agent 以内置工具运行并记录警告），不会拖垮服务。

## 常见定制

| 想做什么 | 改哪里 |
| --- | --- |
| 换模型服务商 | `llm.py`（如 `langchain-deepseek` 的 `ChatDeepSeek`） |
| 加自定义工具 | `main.py` 里 `create_deep_agent(tools=[...])`（`@tool` + `Annotated`/`Field` 描述参数） |
| shell 命令执行 | `backend=LocalShellBackend(root_dir=...)` 激活内置 `execute`，建议配 `interrupt_on={"execute": True}` 审批 |
| 文件持久化 | 换 `FilesystemBackend`（真磁盘）或 `SqliteSaver`/`PostgresSaver` 检查点 |
| 子代理 | `subagents=[SubAgent(name=..., description=..., system_prompt=..., tools=...)]` |

> 注：模型需支持 tool calling；`.env` 已被 .gitignore 忽略，不会提交密钥。
