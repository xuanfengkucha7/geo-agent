"""项目配置管理：从 .env 加载环境变量，支持在 Gemini 与国产模型（OpenAI 兼容接口）间一键切换。"""

from dataclasses import dataclass
import os
from pathlib import Path
from dotenv import load_dotenv

# 项目根目录：src/geo_agent/config.py -> 往上 3 层
PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")


@dataclass(frozen=True)
class Settings:
    """运行配置（不可变对象，避免运行期被意外修改）。"""

    # 模型提供商：默认 gemini；国内无代理演示时可改为 openai（配合 DeepSeek / 通义千问等）
    llm_provider: str = os.getenv("LLM_PROVIDER", "gemini").strip().lower()

    # Gemini 配置
    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "").strip()
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()

    # OpenAI 兼容接口配置（可用于 DeepSeek / 通义千问 / 智谱等）
    openai_api_key: str = os.getenv("OPENAI_API_KEY", "").strip()
    openai_base_url: str = os.getenv("OPENAI_BASE_URL", "https://api.deepseek.com").strip()
    openai_model: str = os.getenv("OPENAI_MODEL", "deepseek-chat").strip()

    # 数据文件路径
    gpkg_path: Path = PROJECT_ROOT / "data" / "changsha.gpkg"
    duckdb_path: Path = PROJECT_ROOT / "data" / "changsha.duckdb"

    # 长沙适用的投影坐标系：WGS 84 / UTM zone 49N（单位：米）
    utm_epsg: int = 32649


def get_settings() -> Settings:
    return Settings()
