"""兼容原启动命令，所有进程使用同一个个人服务应用。"""

from app.profile_main import app, create_app

__all__ = ["app", "create_app"]
