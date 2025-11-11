"""
消息聚合器模块

管理所有会话的消息缓冲区和时间窗口，触发AI分析
"""

from typing import Dict
from astrbot.api.event import AstrMessageEvent
from astrbot.api import logger

from .message_buffer import MessageBuffer
from .time_window import TimeWindow


class MessageAggregator:
    """消息聚合器"""

    def __init__(self, config: dict, ai_analyzer, task_dispatcher):
        """
        初始化消息聚合器

        Args:
            config: 配置字典
            ai_analyzer: AI分析器实例
            task_dispatcher: 任务分发器实例
        """
        self.config = config
        self.ai_analyzer = ai_analyzer
        self.task_dispatcher = task_dispatcher

        # 会话级缓冲区和时间窗口
        self.buffers: Dict[str, MessageBuffer] = {}
        self.windows: Dict[str, TimeWindow] = {}

        # 配置参数
        self.window_timeout = config.get('window_timeout', 5)
        self.extend_timeout = config.get('extend_timeout', 3)
        self.max_messages = config.get('max_messages', 10)

        logger.info(
            f"消息聚合器已初始化 [窗口超时: {self.window_timeout}s, "
            f"延长时间: {self.extend_timeout}s, 最大消息数: {self.max_messages}]"
        )

    async def add_message(self, event: AstrMessageEvent):
        """
        添加消息到聚合器

        Args:
            event: 消息事件
        """
        session_id = event.message_obj.session_id

        # 获取或创建缓冲区
        if session_id not in self.buffers:
            self._create_session_buffer(session_id)

        buffer = self.buffers[session_id]
        window = self.windows[session_id]

        # 添加消息
        buffer.add_message(event)
        logger.debug(f"消息已添加到缓冲区: {session_id}, 当前消息数: {buffer.count()}")

        # 检查是否达到最大消息数
        if buffer.count() >= self.max_messages:
            logger.info(f"达到最大消息数 ({self.max_messages})，立即处理")
            await self._on_window_timeout(session_id)
            return

        # 重置窗口
        await window.reset()

    def _create_session_buffer(self, session_id: str):
        """
        创建会话缓冲区和时间窗口

        Args:
            session_id: 会话ID
        """
        self.buffers[session_id] = MessageBuffer(session_id)
        self.windows[session_id] = TimeWindow(
            session_id=session_id,
            timeout=self.window_timeout,
            extend_timeout=self.extend_timeout,
            callback=lambda: self._on_window_timeout(session_id)
        )
        logger.debug(f"创建会话缓冲区: {session_id}")

    async def _on_window_timeout(self, session_id: str):
        """
        窗口超时回调

        Args:
            session_id: 会话ID
        """
        buffer = self.buffers.get(session_id)
        if not buffer or buffer.is_empty():
            return

        logger.info(f"时间窗口结束，开始处理消息: {session_id}, 消息数: {buffer.count()}")

        try:
            # 获取所有消息
            messages = buffer.get_messages()

            # 调用AI分析
            result = await self.ai_analyzer.analyze_messages(messages)

            if not result:
                logger.warning(f"AI分析未返回结果: {session_id}")
                self._cleanup_session(session_id)
                return

            function_name = result.get('function')
            arguments = result.get('arguments', {})

            logger.info(f"AI分析结果: {function_name}, 参数: {arguments}")

            # 处理结果
            if function_name == 'mark_incomplete':
                # 消息不完整，延长窗口
                reason = arguments.get('reason', '未知')
                logger.info(f"消息不完整，延长窗口: {reason}")
                await self.windows[session_id].extend()

            else:
                # 消息完整，分发任务
                context = {
                    'session_id': session_id,
                    'messages': messages,
                    'conversation_id': messages[0].message_obj.session_id if messages else None,
                    'sender_id': messages[0].message_obj.sender.user_id if messages else None,
                }

                await self.task_dispatcher.dispatch(function_name, arguments, context)

                # 清理缓冲区
                self._cleanup_session(session_id)

        except Exception as e:
            logger.error(f"处理消息时发生异常: {e}", exc_info=True)
            self._cleanup_session(session_id)

    def _cleanup_session(self, session_id: str):
        """
        清理会话缓冲区

        Args:
            session_id: 会话ID
        """
        if session_id in self.buffers:
            self.buffers[session_id].clear()
            del self.buffers[session_id]

        if session_id in self.windows:
            del self.windows[session_id]

        logger.debug(f"会话缓冲区已清理: {session_id}")
