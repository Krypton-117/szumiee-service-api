"""从实际服务入口导出 OpenAPI，不启动服务器或连接数据库。"""

import json
from pathlib import Path

from app.profile_main import app


def export_schema() -> str:
    """使用固定的文档标题，避免把部署环境的 APP_TITLE 写进契约。"""
    schema = app.openapi()
    info = {**schema["info"], "title": "卓工协会服务平台 API"}
    return json.dumps({**schema, "info": info}, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


if __name__ == "__main__":
    target = Path(__file__).resolve().parents[1] / "docs" / "learning.openapi.json"
    target.write_text(export_schema(), encoding="utf-8", newline="\n")
