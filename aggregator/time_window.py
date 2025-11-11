"""
时间窗口模块

管理滑动时间窗口，支持重置和延长
"""

import asyncio
from typing import Callable, Optional
from astrbot.api import logger


class TimeWindow:
    """时间窗口"""

    def __init__(
        self,
        session_id: str,
        timeout: int = 5,
        extend_timeout: int = 3,
        callback: Optional[Callable] = None
    ):
        """
        初始化时间窗口

        Args:
            session_id: 会话ID
            timeout: 默认超时时间(秒)
            extend_timeout: 延长超时时间(秒)
            callback: 超时回调函数
        """
        self.session_id = session_id
        self.timeout = timeout
        self.extend_timeout = extend_timeout
        self.callback = callback
        self._task: Optional[asyncio.Task] = None
        self._is_running = False

    async def start(self):
        """启动窗口计时"""
        await self._cancel_current_task()

        self._is_running = True
        self._task = asyncio.create_task(self._wait_timeout(self.timeout))

    async def reset(self):
        """重置窗口（收到新消息时调用）"""
        if not self._is_running:
            await self.start()
        else:
            await self._cancel_current_task()
            self._task = asyncio.create_task(self._wait_timeout(self.timeout))

    async def extend(self):
        """延长窗口（AI判断需要更多时间）"""
        if self._is_running:
            await self._cancel_current_task()
            self._task = asyncio.create_task(self._wait_timeout(self.extend_timeout))
            logger.debug(f"时间窗口延长 {self.extend_timeout}秒: {self.session_id}")

    async def stop(self):
        """停止窗口"""
        self._is_running = False
        await self._cancel_current_task()

    async def _cancel_current_task(self):
        """取消当前任务"""
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    async def _wait_timeout(self, timeout: int):
        """等待超时"""
        try:
            await asyncio.sleep(timeout)

            # 超时触发回调
            if self.callback and self._is_running:
                logger.debug(f"时间窗口超时，触发回调: {self.session_id}")
                await self.callback()

            self._is_running = False

        except asyncio.CancelledError:
            # 任务被取消，正常情况
            pass
        except Exception as e:
            logger.error(f"时间窗口异常: {e}")
            self._is_running = False
