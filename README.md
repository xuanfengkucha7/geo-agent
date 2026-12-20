# Geo-Agent（自然语言空间分析助手）

一个结合 **GIS 空间分析** 与 **大模型 Function Calling / Agent** 的实践项目（以长沙市空间数据为演示场景）。

## 当前进度

- [x] 项目初始化（`uv` + Python 3.12 + `google-genai`）
- [x] 基础连通性测试（`hello.py`）
- [x] 第一个 GIS 工具函数调用：Haversine 球面距离计算（`tool_demo.py`）
- [ ] 接入长沙市 OpenStreetMap 数据与 PostGIS 空间数据库
- [ ] 封装空间分析工具集（缓冲区、叠加分析、POI 查询等）
- [ ] Streamlit + 地图可视化界面

## 快速运行

1. 复制配置文件并填入你的 Gemini API Key：
   ```bash
   cp .env.example .env
   ```
2. 运行测试：
   ```bash
   uv run hello.py
   uv run tool_demo.py
   ```
