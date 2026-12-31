"""自定义 bash 工具：通过 Niubash 的 bash.exe 给 Agent 一个真 POSIX shell。

deepagents 内置的 execute 工具在 Windows 上走 cmd.exe（subprocess shell=True
的默认外壳），bash 语法（$VAR、$(...)、单引号）会翻车。本工具直接调用
Niubash 自带的 GNU bash，把命令语义统一成 POSIX；文件工具仍由 backend 提供。
"""

import asyncio
import os
from typing import Annotated

from langchain_core.tools import tool
from pydantic import Field

# Niubash 主程序：实测支持 -c 非交互执行，行为与其内置 bash.exe 一致（已验证）
# 备选：C:\Users\liuxi\AppData\Local\Programs\Niubash\winuxcmd\bin\bash.exe
BASH_EXE = r"C:\Users\liuxi\AppData\Local\Programs\Niubash\niu.exe"

# 输出上限，与 LocalShellBackend 的 100KB 截断对齐，防止大输出撑爆模型上下文
_MAX_OUTPUT_CHARS = 100_000


@tool("bash")
async def bash_tool(
    command: Annotated[str, Field(description="要执行的 bash 命令，支持管道、重定向、$VAR、$(...) 等 POSIX 语法")],
    timeout_seconds: Annotated[int, Field(default=60, ge=1, le=600, description="超时秒数，超时后进程被强杀")] = 60,
) -> str:
    """在 Niubash GNU bash 中执行 shell 命令。

    真 POSIX 语义（管道/重定向/$VAR/命令替换均可用），工作目录为项目根。
    stdout 与 stderr 合并返回，stderr 行带 [stderr] 前缀；非 0 退出码
    会在尾部附加 Exit code: N。
    """
    proc = await asyncio.create_subprocess_exec(
        BASH_EXE, "-c", command,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        stdin=asyncio.subprocess.DEVNULL,  # 防止命令等待输入而挂死
        cwd=os.getcwd(),
    )
    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout_seconds)
    except asyncio.TimeoutError:
        try:
            proc.kill()
            await proc.wait()
        except ProcessLookupError:  # 命令恰好在强杀前自己退出了
            pass
        return (
            f"Error: 命令超过 {timeout_seconds} 秒被终止（exit code 124）。"
            "长任务请拆成多步或调大 timeout_seconds。"
        )

    def _decode(data: bytes) -> str:
        return data.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")

    parts: list[str] = []
    if out := _decode(stdout):
        parts.append(out)
    if err := _decode(stderr):
        parts.extend(f"[stderr] {line}" for line in err.rstrip().split("\n") if line.strip())
    output = "\n".join(parts) if parts else "<no output>"
    if len(output) > _MAX_OUTPUT_CHARS:
        output = output[:_MAX_OUTPUT_CHARS] + f"\n\n... 输出超过 {_MAX_OUTPUT_CHARS} 字符被截断。"
    if proc.returncode != 0:
        output = f"{output.rstrip()}\n\nExit code: {proc.returncode}"
    return output
