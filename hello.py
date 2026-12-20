import os                      # 类似 C# 的 using System;
import sys
from dotenv import load_dotenv # 从 .env 文件读取配置
from google import genai
from google.genai import types, errors

load_dotenv()                  # 把 .env 里的内容加载成环境变量

# ---------- 1. 检查配置，避免出现看不懂的报错 ----------
api_key = os.getenv("GEMINI_API_KEY")
model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")  # 没配置时使用默认值

if not api_key or api_key == "your-api-key-here":
    sys.exit("❌ 没有读取到 Key：请在 .env 里写成 GEMINI_API_KEY=你的Key（Key 在等号右边）")

# ---------- 2. 创建客户端：设置超时，只尝试一次，避免一直卡住 ----------
client = genai.Client(         # 创建对象不需要 new
    api_key=api_key,
    http_options=types.HttpOptions(
        timeout=30_000,                                          # 超时时间 30 秒（单位毫秒）
        retry_options=types.HttpRetryOptions(attempts=1),        # 失败后不自动重试
    ),
)

# ---------- 3. 调用模型，并把常见错误翻译成中文提示 ----------
try:
    response = client.models.generate_content(
        model=model,
        contents="用一句话介绍长沙",
    )
    print(response.text)
except errors.APIError as e:   # 类似 C# 的 catch (ApiException e)
    hints = {
        400: "请求有误，或 Key 无效。检查 Key 是否完整复制",
        403: "没有权限。Key 可能已被删除或被禁用",
        404: f"找不到模型 {model}。在 .env 里把 GEMINI_MODEL 换成可用的模型",
        429: "请求太频繁或免费额度用完，稍后再试",
        503: f"模型 {model} 当前访问量太大。稍后再试，或换一个模型",
        504: "请求超时。换一个更快的模型，或稍后再试",
    }
    sys.exit(f"❌ 调用失败（{e.code}）：{hints.get(e.code, e.message)}")
