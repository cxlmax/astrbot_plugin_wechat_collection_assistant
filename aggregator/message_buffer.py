"""
消息缓冲区模块

存储单个会话的消息队列，支持消息聚合
"""

from datetime import datetime
from typing import List
from astrbot.api.event import AstrMessageEvent


class MessageBuffer:
    """消息缓冲区"""

    def __init__(self, session_id: str):
        """
        初始化消息缓冲区

        Args:
            session_id: 会话ID
        """
        self.session_id = session_id
        self.messages: List[AstrMessageEvent] = []
        self.last_message_time: datetime = None
        self.created_at = datetime.now()

    def add_message(self, event: AstrMessageEvent):
        """
        添加消息到缓冲区

        Args:
            event: 消息事件
        """
        self.messages.append(event)
        self.last_message_time = datetime.now()

    def get_messages(self) -> List[AstrMessageEvent]:
        """
        获取所有消息

        Returns:
            消息列表副本
        """
        return self.messages.copy()

    def clear(self):
        """清空缓冲区"""
        self.messages.clear()
        self.last_message_time = None

    def count(self) -> int:
        """
        获取消息数量

        Returns:
            消息数量
        """
        return len(self.messages)

    def is_empty(self) -> bool:
        """
        判断缓冲区是否为空

        Returns:
            是否为空
        """
        return len(self.messages) == 0

    def get_time_since_last_message(self) -> float:
        """
        获取距离最后一条消息的时间(秒)

        Returns:
            时间间隔(秒)
        """
        if not self.last_message_time:
            return 0

        delta = datetime.now() - self.last_message_time
        return delta.total_seconds()
