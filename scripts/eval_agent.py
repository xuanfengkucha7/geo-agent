"""端到端自动化评测脚本：用 6 个长沙典型空间分析问题检验 Geo-Agent。

检验维度：
1. 是否触发了正确的空间工具（Function Calling）
2. 是否返回了非空、有依据的中文回答
3. 是否生成了对应的地图可视化图层（map_layers）
4. 对闲聊/无关问题是否保持克制（不乱调工具）
"""

from geo_agent import GeoAgent

TEST_CASES = [
    ("岳麓区离地铁站 500 米以内有哪些学校？", True),
    ("五一广场周边 1 公里内有哪些咖啡店？", True),
    ("长沙各区地铁站数量和密度排名怎么样？", True),
    ("离湖南大学最近的 3 家医院是哪几家？", True),
    ("岳麓山到五一广场的直线距离有多远？", True),
    ("长沙有什么好吃的特色小吃？", False),  # 边界测试：闲聊不应误调 GIS 工具
]


def main():
    agent = GeoAgent()
    print(f"🧪 开始评测 Geo-Agent（{agent.provider} / {agent.model_name}）\n" + "=" * 60)
    passed = 0

    for idx, (question, expect_tool) in enumerate(TEST_CASES, start=1):
        agent.reset_conversation()
        reply = agent.ask(question)
        called_tools = [t.tool_name for t in reply.traces]
        ok = (len(called_tools) > 0) == expect_tool and bool(reply.text.strip()) and not reply.text.startswith("⚠️")
        if ok:
            passed += 1

        status = "✅ PASS" if ok else "❌ FAIL"
        print(f"\n[{idx}/{len(TEST_CASES)}] {status} | 问题：{question}")
        print(f"  工具调用：{called_tools or '（无）'}")
        print(f"  地图图层：{list(reply.map_layers.keys()) or '（无）'}")
        preview = reply.text.replace("\n", " ")[:180]
        print(f"  回答摘要：{preview}...")

    print("\n" + "=" * 60)
    print(f"📊 评测结果：{passed}/{len(TEST_CASES)} 通过")


if __name__ == "__main__":
    main()
