"""
任务分发器模块

根据Function名称分发任务到对应处理器
"""

from typing import Dict, Optional
from astrbot.api import logger


class TaskDispatcher:
    """任务分发器"""

    def __init__(
        self,
        reminder_handler=None,
        link_handler=None,
        tag_handler=None
    ):
        """
        初始化任务分发器

        Args:
            reminder_handler: 提醒处理器
            link_handler: 链接处理器
            tag_handler: 标签处理器
        """
        self.handlers = {}

        if reminder_handler:
            self.handlers['create_reminder'] = reminder_handler
        if link_handler:
            self.handlers['process_link'] = link_handler
        if tag_handler:
            self.handlers['tag_content'] = tag_handler

        logger.info(f"任务分发器已初始化，已注册处理器: {list(self.handlers.keys())}")

    async def dispatch(self, function_name: str, arguments: dict, context: dict):
        """
        分发任务到对应处理器

        Args:
            function_name: 函数名
            arguments: 函数参数
            context: 上下文信息（包含session_id、messages等）
        """
        handler = self.handlers.get(function_name)

        if not handler:
            logger.error(f"未找到处理器: {function_name}")
            return

        try:
            logger.info(f"分发任务: {function_name}")
            await handler.handle(arguments, context)
            logger.info(f"任务处理完成: {function_name}")

        except Exception as e:
            logger.error(f"任务处理异常 [{function_name}]: {e}", exc_info=True)

    def register_handler(self, function_name: str, handler):
        """
        注册处理器

        Args:
            function_name: 函数名
            handler: 处理器实例
        """
        self.handlers[function_name] = handler
        logger.info(f"已注册处理器: {function_name}")
