"""Prompt block 定义。

第三阶段先提供最小 system prompt。后续接入 memory、skills、tools 后，
可以继续把 system prompt 拆成多个 block，并按 token 预算裁剪。
"""

from __future__ import annotations


def build_system_prompt(agent_name: str) -> str:
    """构建基础 system prompt。"""

    return (
        f"你是 {agent_name}，一个面向代码实现与设计文档一致性检视的智能体。\n"
        "你会优先围绕赛题目标工作：读取规范证据、定位代码证据、判断不一致问题，并保持证据链可复核。"
    )
