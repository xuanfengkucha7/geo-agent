"""多模型适配的 GIS 空间分析 Agent。

支持两种后端（通过 .env 的 LLM_PROVIDER 一键切换）：
1. gemini（默认）：使用 google-genai SDK 的 Chat + Automatic Function Calling。
2. openai（DeepSeek / 通义千问 / 智谱等国产模型兼容接口）：手动实现显式 while 工具调用循环，
   既解决国内无代理演示问题，也清晰展示了 Agent 核心循环原理。
"""

from __future__ import annotations

from dataclasses import dataclass
import inspect
import json
from typing import Any, Callable

from google import genai
from google.genai import errors as genai_errors, types as genai_types

from .config import Settings, get_settings
from .spatial_db import SpatialDB
from .tools import ToolContext, ToolTrace, create_gis_tools

SYSTEM_PROMPT = """你是一个专业的长沙市 GIS 空间分析智能助手（Geo-Agent）。
你可以调用本地 DuckDB Spatial 空间数据库中的真实 OpenStreetMap 数据来回答用户关于长沙市六区（岳麓区、天心区、芙蓉区、开福区、雨花区、望城区）的空间查询与分析问题。

工作规范：
1. **严禁编造空间数据**：凡是涉及数量、距离、位置、排名或周边设施的问题，必须先调用对应的 GIS 工具，严格依据工具返回的真实数据作答。
2. **明确数据边界**：本数据库基于 OpenStreetMap 公开矢量数据构建，仅覆盖长沙主城六区和 7 类设施（地铁站、学校、医院、公园、咖啡店、酒店、商场）及常用地标。如果查询结果为空或超出覆盖范围，如实说明原因并给出替代查询建议，不要瞎猜。
3. **专业清晰表达**：
   - 先用一句话给出核心结论（总数、关键发现）；
   - 再用简洁的列表或表格展示关键明细（名称、所属区、距离米/千米）；
   - 必要时简短说明空间计算口径（如“基于长沙 UTM 49N 投影坐标系计算直线距离”）。
4. **注意中文关键词**：用户问“中小学”时，OpenStreetMap 里学校数据可能包含小学、中学、大学等，可先查 `target_category="学校"` 再在回答中区分说明，或按需传关键词过滤。
"""


@dataclass
class AgentReply:
    """Agent 单轮回复的标准结构。"""

    text: str
    traces: list[ToolTrace]
    map_layers: dict[str, Any]
    provider: str
    model: str


def _python_type_to_json_schema(annotation: Any) -> str:
    if annotation in (int, "int"):
        return "integer"
    if annotation in (float, "float"):
        return "number"
    if annotation in (bool, "bool"):
        return "boolean"
    return "string"


def _func_to_openai_tool(fn: Callable[..., Any]) -> dict[str, Any]:
    """将带类型标注与 docstring 的 Python 函数自动转为 OpenAI tools JSON Schema。"""
    sig = inspect.signature(fn)
    properties: dict[str, Any] = {}
    required: list[str] = []

    for param_name, param in sig.parameters.items():
        properties[param_name] = {
            "type": _python_type_to_json_schema(param.annotation),
            "description": f"参数 {param_name}",
        }
        if param.default is inspect.Parameter.empty:
            required.append(param_name)

    return {
        "type": "function",
        "function": {
            "name": fn.__name__,
            "description": (fn.__doc__ or fn.__name__).strip(),
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": required,
            },
        },
    }


class GeoAgent:
    """长沙自然语言空间分析 Agent（支持多轮对话与模型热切换）。"""

    def __init__(self, settings: Settings | None = None, db: SpatialDB | None = None):
        self.settings = settings or get_settings()
        self.db = db or SpatialDB(self.settings.duckdb_path)
        self.ctx = ToolContext(db=self.db)
        self.tools = create_gis_tools(self.ctx)
        self.tool_map = {fn.__name__: fn for fn in self.tools}

        self.provider = self.settings.llm_provider
        self._gemini_client = None
        self._gemini_chat = None
        self._openai_client = None
        self._openai_messages: list[dict[str, Any]] = []

        self._init_backend()

    @property
    def model_name(self) -> str:
        return self.settings.gemini_model if self.provider == "gemini" else self.settings.openai_model

    def _init_backend(self) -> None:
        if self.provider == "gemini":
            if not self.settings.gemini_api_key or self.settings.gemini_api_key == "your-api-key-here":
                raise ValueError("未配置有效的 GEMINI_API_KEY，请检查项目根目录的 .env 文件。")
            if self._gemini_client is None:
                self._gemini_client = genai.Client(
                    api_key=self.settings.gemini_api_key,
                    http_options=genai_types.HttpOptions(
                        timeout=45_000,
                        retry_options=genai_types.HttpRetryOptions(attempts=2),
                    ),
                )
            self._gemini_chat = self._gemini_client.chats.create(
                model=self.settings.gemini_model,
                config=genai_types.GenerateContentConfig(
                    system_instruction=SYSTEM_PROMPT,
                    tools=self.tools,
                    temperature=0.2,
                ),
            )
        elif self.provider == "openai":
            if not self.settings.openai_api_key:
                raise ValueError("LLM_PROVIDER=openai 时必须在 .env 中配置 OPENAI_API_KEY。")
            from openai import OpenAI

            self._openai_client = OpenAI(
                api_key=self.settings.openai_api_key,
                base_url=self.settings.openai_base_url,
                timeout=45.0,
            )
            self._openai_messages = [{"role": "system", "content": SYSTEM_PROMPT}]
        else:
            raise ValueError(f"不支持的 LLM_PROVIDER: {self.provider}，请设为 gemini 或 openai。")

    def reset_conversation(self) -> None:
        """清空多轮对话历史，重新开始会话。"""
        self.ctx.reset_turn()
        self._init_backend()

    def ask(self, user_message: str) -> AgentReply:
        """发送一条用户自然语言消息，返回文字回答 + 工具轨迹 + 地图图层。"""
        self.ctx.reset_turn()

        if self.provider == "gemini":
            text = self._ask_gemini(user_message)
        else:
            text = self._ask_openai(user_message)

        return AgentReply(
            text=text,
            traces=list(self.ctx.traces),
            map_layers=dict(self.ctx.map_layers),
            provider=self.provider,
            model=self.model_name,
        )

    def _ask_gemini(self, user_message: str) -> str:
        try:
            response = self._gemini_chat.send_message(user_message)
            return response.text or "（模型未返回文本内容，请换个方式提问）"
        except genai_errors.APIError as e:
            hints = {
                400: "请求参数有误或 Key 无效",
                403: "API Key 无权限或已被禁用",
                404: f"找不到模型 {self.settings.gemini_model}",
                429: "请求过于频繁或免费额度暂时用完，请稍后再试",
                503: f"模型 {self.settings.gemini_model} 当前负载过高，请稍后重试或在 .env 更换模型",
                504: "模型响应超时，请稍后再试",
            }
            return f"⚠️ 模型调用失败（HTTP {e.code}）：{hints.get(e.code, e.message)}"

    def _ask_openai(self, user_message: str, max_steps: int = 6) -> str:
        """显式 Agent 循环：模型 -> tool_calls -> 本地执行 -> 回传结果 -> 直到模型给出最终回答。"""
        self._openai_messages.append({"role": "user", "content": user_message})
        openai_tools = [_func_to_openai_tool(fn) for fn in self.tools]

        for _ in range(max_steps):
            completion = self._openai_client.chat.completions.create(
                model=self.settings.openai_model,
                messages=self._openai_messages,
                tools=openai_tools,
                temperature=0.2,
            )
            msg = completion.choices[0].message
            assistant_entry: dict[str, Any] = {
                "role": "assistant",
                "content": msg.content or "",
            }
            if msg.tool_calls:
                assistant_entry["tool_calls"] = [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {
                            "name": tc.function.name,
                            "arguments": tc.function.arguments,
                        },
                    }
                    for tc in msg.tool_calls
                ]
            self._openai_messages.append(assistant_entry)

            if not msg.tool_calls:
                return msg.content or "（模型未返回内容）"

            for tc in msg.tool_calls:
                fn_name = tc.function.name
                fn = self.tool_map.get(fn_name)
                if not fn:
                    result = {"error": f"未知工具：{fn_name}"}
                else:
                    try:
                        kwargs = json.loads(tc.function.arguments or "{}")
                        result = fn(**kwargs)
                    except Exception as exc:
                        result = {"error": f"工具执行失败：{exc}"}

                self._openai_messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": json.dumps(result, ensure_ascii=False),
                    }
                )

        return "⚠️ 工具调用步数达到上限，请把问题拆得更具体一些。"
