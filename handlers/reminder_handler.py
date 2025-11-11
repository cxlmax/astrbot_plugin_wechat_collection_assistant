"""
提醒处理器模块

处理提醒任务的创建、调度和发送
"""

import json
from datetime import datetime
from typing import Optional
import mysql.connector
from astrbot.api import logger

try:
    from apscheduler.schedulers.asyncio import AsyncIOScheduler
    APSCHEDULER_AVAILABLE = True
except ImportError:
    APSCHEDULER_AVAILABLE = False
    logger.warning("apscheduler未安装，提醒功能将不可用")

from ..utils.time_parser import parse_time_expression, format_time_delta
from ..storage.markdown_writer import MarkdownWriter


class ReminderHandler:
    """提醒处理器"""

    def __init__(
        self,
        db_manager,
        scheduler: Optional[AsyncIOScheduler],
        markdown_writer: MarkdownWriter,
        context
    ):
        """
        初始化提醒处理器

        Args:
            db_manager: 数据库管理器（连接池）
            scheduler: APScheduler调度器
            markdown_writer: Markdown写入器
            context: AstrBot Context (用于发送消息)
        """
        if not APSCHEDULER_AVAILABLE:
            raise ImportError("请先安装apscheduler: pip install apscheduler")

        self.db_manager = db_manager
        self.scheduler = scheduler
        self.markdown_writer = markdown_writer
        self.context = context

        logger.info("[提醒处理器] 提醒处理器已初始化")

    async def handle(self, arguments: dict, context: dict):
        """
        处理提醒任务

        Args:
            arguments: 函数参数 {time_expression, content}
            context: 上下文 {session_id, messages, conversation_id, sender_id}
        """
        try:
            time_expression = arguments.get('time_expression')
            content = arguments.get('content')

            if not time_expression or not content:
                logger.error("提醒参数不完整")
                return

            # 1. 解析时间
            remind_time = parse_time_expression(time_expression)
            if not remind_time:
                logger.error(f"无法解析时间表达式: {time_expression}")
                return

            # 2. 创建定时任务
            job = self.scheduler.add_job(
                self._send_reminder,
                trigger='date',
                run_date=remind_time,
                args=[context, content],
                id=None,  # 自动生成ID
                replace_existing=False
            )

            logger.info(f"提醒任务已创建: {job.id}, 时间: {remind_time}")

            # 3. 保存到数据库
            await self._save_to_db(
                job_id=job.id,
                conversation_id=context.get('conversation_id'),
                creator_id=context.get('sender_id'),
                remind_time=remind_time,
                content=content,
                original_messages=context.get('messages', [])
            )

            # 4. 保存Markdown
            markdown_path = await self.markdown_writer.write_reminder(
                remind_time=remind_time,
                content=content,
                time_expression=time_expression
            )

            # 5. 更新数据库记录markdown路径
            await self._update_markdown_path(job.id, markdown_path)

            # 6. 发送确认消息
            time_delta_str = format_time_delta(remind_time)
            confirm_msg = f"✅ 提醒已设置\n时间: {remind_time.strftime('%Y-%m-%d %H:%M:%S')}\n内容: {content}\n倒计时: {time_delta_str}"

            logger.info(f"提醒确认: {confirm_msg}")

        except Exception as e:
            logger.error(f"处理提醒任务异常: {e}", exc_info=True)

    async def _save_to_db(
        self,
        job_id: str,
        conversation_id: str,
        creator_id: str,
        remind_time: datetime,
        content: str,
        original_messages: list
    ):
        """保存提醒到数据库"""
        try:
            logger.info(f"[提醒处理器] 保存提醒: job_id={job_id}, time={remind_time}")
            conn = self.db_manager.get_connection()
            cursor = conn.cursor()

            # 序列化原始消息
            original_json = json.dumps([
                {
                    'sender': msg.message_obj.sender.nickname,
                    'content': msg.message_obj.message_str,
                    'timestamp': msg.message_obj.timestamp
                }
                for msg in original_messages
            ], ensure_ascii=False)

            cursor.execute('''
                INSERT INTO reminders
                (job_id, conversation_id, creator_id, remind_time, content, original_message)
                VALUES (%s, %s, %s, %s, %s, %s)
            ''', (job_id, conversation_id, creator_id, remind_time, content, original_json))

            conn.commit()
            cursor.close()
            conn.close()

            logger.info(f"[提醒处理器] 提醒已保存到数据库: {job_id}")

        except Exception as e:
            logger.error(f"[提醒处理器] 保存提醒到数据库失败: {e}")

    async def _update_markdown_path(self, job_id: str, markdown_path: str):
        """更新Markdown路径"""
        try:
            logger.info(f"[提醒处理器] 更新Markdown路径: job_id={job_id}, path={markdown_path}")
            conn = self.db_manager.get_connection()
            cursor = conn.cursor()

            cursor.execute('''
                UPDATE reminders SET markdown_path = %s WHERE job_id = %s
            ''', (markdown_path, job_id))

            conn.commit()
            cursor.close()
            conn.close()

            logger.info(f"[提醒处理器] Markdown路径已更新")

        except Exception as e:
            logger.error(f"[提醒处理器] 更新Markdown路径失败: {e}")

    async def _send_reminder(self, context: dict, content: str):
        """发送提醒消息（由调度器调用）"""
        try:
            session_id = context.get('session_id')
            logger.info(f"发送提醒: {session_id}, 内容: {content}")

            # 使用AstrBot API发送消息
            # TODO: 实际发送消息需要根据AstrBot的API来实现

            # 更新数据库状态为已发送
            # TODO: 根据job_id更新状态

        except Exception as e:
            logger.error(f"发送提醒失败: {e}", exc_info=True)
