"""个人资料用例依赖的可替换端口。"""

from typing import Protocol

from .models import ProfileFields


class ProfileReader(Protocol):
    """在调用方提供的只读事务内读取一个账号的资料。"""

    def read(self, connection, account_id: str) -> ProfileFields:
        """按业务账号标识读取资料，不读取其他账号。"""
        ...
