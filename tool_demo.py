import math
import os
import sys
from dotenv import load_dotenv
from google import genai
from google.genai import errors, types

load_dotenv()

# ---------- 1. 检查配置 ----------
api_key = os.getenv("GEMINI_API_KEY")
model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")

if not api_key or api_key == "your-api-key-here":
    sys.exit("❌ 没有读取到 Key：请在 .env 里写成 GEMINI_API_KEY=你的Key（Key 在等号右边）")


# ---------- 2. 定义一个给大模型调用的“工具函数” ----------
def calculate_distance(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    """使用 Haversine 公式计算地球表面两个经纬度点之间的直线（球面）距离，单位为千米（km）。

    Args:
        lon1: 第一个点的经度（十进制度，如 112.94）
        lat1: 第一个点的纬度（十进制度，如 28.18）
        lon2: 第二个点的经度（十进制度，如 112.98）
        lat2: 第二个点的纬度（十进制度，如 28.20）

    Returns:
        两点间的球面距离（千米，保留两位小数）。
    """
    r = 6371.0  # 地球平均半径（千米）

    # 角度转弧度（三角函数默认用弧度）
    lon1_rad, lat1_rad, lon2_rad, lat2_rad = map(math.radians, [lon1, lat1, lon2, lat2])
    dlon = lon2_rad - lon1_rad
    dlat = lat2_rad - lat1_rad

    # Haversine 公式
    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(lat1_rad) * math.cos(lat2_rad) * math.sin(dlon / 2) ** 2
    )
    distance_km = round(2 * r * math.asin(math.sqrt(a)), 2)

    # 打印日志，方便你在终端直观看到：确实是大模型调用了这个函数
    print(f"🔧 [工具被调用] calculate_distance({lon1}, {lat1}, {lon2}, {lat2}) -> {distance_km} km")
    return distance_km


# ---------- 3. 创建客户端 ----------
client = genai.Client(
    api_key=api_key,
    http_options=types.HttpOptions(
        timeout=30_000,
        retry_options=types.HttpRetryOptions(attempts=1),
    ),
)

# ---------- 4. 把工具交给大模型，并提问 ----------
question = "岳麓山（112.94, 28.18）到五一广场（112.98, 28.20）直线距离多远？"
print(f"🧑 提问：{question}\n")

try:
    # 创建对话会话，并把 Python 函数放进 tools 列表里交给大模型
    chat = client.chats.create(
        model=model,
        config=types.GenerateContentConfig(
            tools=[calculate_distance],
        ),
    )
    response = chat.send_message(question)
    print(f"\n🤖 回答：{response.text}")
except errors.APIError as e:
    hints = {
        400: "请求有误，或 Key 无效。检查 Key 是否完整复制",
        403: "没有权限。Key 可能已被删除或被禁用",
        404: f"找不到模型 {model}。在 .env 里把 GEMINI_MODEL 换成可用的模型",
        429: "请求太频繁或免费额度用完，稍后再试",
        503: f"模型 {model} 当前访问量太大。稍后再试，或换一个模型",
        504: "请求超时。换一个更快的模型，或稍后再试",
    }
    sys.exit(f"❌ 调用失败（{e.code}）：{hints.get(e.code, e.message)}")
