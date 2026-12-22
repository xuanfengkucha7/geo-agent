"""Geo-Agent：自然语言驱动的长沙市 GIS 空间分析智能体。"""

from .agent import AgentReply, GeoAgent
from .config import Settings, get_settings
from .spatial_db import SpatialDB

__all__ = ["GeoAgent", "AgentReply", "SpatialDB", "Settings", "get_settings"]


def main() -> None:
    """命令行交互入口：uv run geo-agent"""
    agent = GeoAgent()
    print("🗺️  Geo-Agent 长沙空间分析助手（命令行模式）")
    print(f"    当前模型：{agent.provider} / {agent.model_name}")
    print("    输入问题回车即可，输入 exit 退出，输入 reset 清空对话。\n")

    while True:
        try:
            q = input("🧑 你：").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n再见！")
            break

        if not q:
            continue
        if q.lower() in ("exit", "quit", "q"):
            print("再见！")
            break
        if q.lower() == "reset":
            agent.reset_conversation()
            print("🔄 已重置对话历史。\n")
            continue

        reply = agent.ask(q)
        if reply.traces:
            print("🔍 [工具调用过程]")
            for tr in reply.traces:
                print(f"   - {tr.tool_name}({tr.args}) -> {tr.summary} ({tr.elapsed_ms}ms)")
        print(f"\n🤖 Geo-Agent：\n{reply.text}\n")
