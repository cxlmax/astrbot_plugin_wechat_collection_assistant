'''
AstrBot 智能消息收集与提醒插件

功能：
1. 自动保存所有聊天记录到数据库
2. 保存图片、语音等媒体文件
3. 智能消息聚合与AI分析
4. 自动提醒功能
5. 链接内容保存
6. 智能标签管理
7. 提供查询历史记录的指令
'''

from astrbot.api.event import filter, AstrMessageEvent
from astrbot.api.star import Context, Star, register
from astrbot.api import logger
from astrbot.api.message_components import Plain, Image, Record
import astrbot.api.message_components as Comp
from datetime import datetime
import os
import asyncio
import shutil
import base64
import uuid
import json

# 数据库依赖
import mysql.connector

# 新增：导入所有新模块
from aggregator.message_aggregator import MessageAggregator
from ai_analyzer.qwen_agent import QwenAgentAnalyzer
from handlers.base import TaskDispatcher
from handlers.reminder_handler import ReminderHandler
from handlers.tag_handler import TagHandler, TagNormalizer, TagManager
from handlers.link_handler.handlers import LinkProcessor
from storage.database import init_extended_tables
from storage.markdown_writer import MarkdownWriter
from utils.db_manager import DatabaseManager  # 新增：数据库管理器

try:
    from apscheduler.schedulers.asyncio import AsyncIOScheduler
    APSCHEDULER_AVAILABLE = True
except ImportError:
    APSCHEDULER_AVAILABLE = False
    logger.warning("apscheduler未安装，提醒功能将不可用")

@register(
    "wechat_history",
    "chan",
    "智能消息收集与提醒插件",
    "2.0.0"
)
class WeChatHistoryPlugin(Star):
    def __init__(self, context: Context, config: dict):
        super().__init__(context)
        self.config = config

        # 初始化数据库连接配置
        self.db_config = {
            'host': config.get('db_host', 'localhost'),
            'port': config.get('db_port', 3306),
            'user': config.get('db_user', 'root'),
            'password': config.get('db_password', ''),
            'database': config.get('db_name', 'wechat_history'),
        }

        # 媒体文件存储路径
        self.media_base_path = config.get('media_path', './data/wechat_media')
        os.makedirs(self.media_base_path, exist_ok=True)

        # 媒体保存配置
        self.save_images = config.get('save_images', True)
        self.save_voices = config.get('save_voices', True)

        # 新增：智能功能开关
        self.enable_smart_features = config.get('enable_smart_features', True)
        self.smart_whitelist_mode = config.get('smart_whitelist_mode', False)
        self.enable_reminder = config.get('reminder', {}).get('enabled', True)
        self.enable_link_handler = config.get('link_handler', {}).get('enabled', True)
        self.enable_tag_handler = config.get('tag_handler', {}).get('enabled', True)

        # 新增：初始化数据库管理器（连接池+缓存）
        logger.info("=" * 60)
        logger.info("🚀 开始初始化数据库管理器...")
        try:
            self.db_manager = DatabaseManager(self.db_config)
            logger.info("✅ 数据库管理器初始化成功")
        except Exception as e:
            logger.error(f"❌ 数据库管理器初始化失败: {e}", exc_info=True)
            self.db_manager = None
        logger.info("=" * 60)

        # 初始化数据库表
        asyncio.create_task(self.init_database())

        # 新增：初始化智能功能组件
        if self.enable_smart_features:
            self._init_smart_components()
        else:
            logger.info("智能功能已禁用")

        logger.info(f"微信聊天记录插件已加载 [图片保存: {self.save_images}, 语音保存: {self.save_voices}, 智能功能: {self.enable_smart_features}]")

    def _init_smart_components(self):
        """初始化智能功能组件"""
        try:
            logger.info("🔧 开始初始化智能功能组件...")

            # 1. 初始化Markdown写入器
            markdown_base_path = self.config.get('markdown_storage', {}).get('base_path', './data/knowledge_base')
            self.markdown_writer = MarkdownWriter(markdown_base_path)
            logger.info(f"✅ Markdown写入器已初始化: {markdown_base_path}")

            # 2. 初始化APScheduler调度器（用于提醒）
            if APSCHEDULER_AVAILABLE and self.enable_reminder:
                self.scheduler = AsyncIOScheduler()
                self.scheduler.start()
                logger.info("✅ 定时调度器已启动")
            else:
                self.scheduler = None
                logger.info("⏭️ 定时调度器未启用")

            # 3. 初始化AI分析器
            qwen_api_key = self.config.get('qwen_api_key')
            if not qwen_api_key:
                logger.warning("⚠️ 未配置qwen_api_key，智能分析功能将不可用")
                self.ai_analyzer = None
                return

            qwen_model = self.config.get('qwen_model', 'qwen-turbo')
            self.ai_analyzer = QwenAgentAnalyzer(qwen_api_key, qwen_model)
            logger.info(f"✅ AI分析器已初始化: model={qwen_model}")

            # 4. 初始化标签系统（传入 db_manager）
            if self.enable_tag_handler:
                logger.info("🔧 初始化标签系统...")
                self.tag_normalizer = TagNormalizer(self.db_manager)
                self.tag_manager = TagManager(self.db_manager, self.tag_normalizer)
                self.tag_handler = TagHandler(
                    self.db_manager,
                    self.tag_manager,
                    self.markdown_writer,
                    self.ai_analyzer
                )
                logger.info("✅ 标签系统已初始化")
            else:
                self.tag_handler = None
                logger.info("⏭️ 标签系统未启用")

            # 5. 初始化提醒处理器（传入 db_manager）
            if self.enable_reminder and self.scheduler:
                logger.info("🔧 初始化提醒处理器...")
                self.reminder_handler = ReminderHandler(
                    self.db_manager,
                    self.scheduler,
                    self.markdown_writer,
                    self.context
                )
                logger.info("✅ 提醒处理器已初始化")
            else:
                self.reminder_handler = None
                logger.info("⏭️ 提醒处理器未启用")

            # 6. 初始化链接处理器（传入 db_manager）
            if self.enable_link_handler:
                logger.info("🔧 初始化链接处理器...")
                self.link_processor = LinkProcessor(
                    self.db_manager,
                    self.markdown_writer,
                    self.ai_analyzer,
                    self.tag_manager if self.enable_tag_handler else None
                )
                logger.info("✅ 链接处理器已初始化")
            else:
                self.link_processor = None
                logger.info("⏭️ 链接处理器未启用")

            # 7. 初始化任务分发器
            logger.info("🔧 初始化任务分发器...")
            self.task_dispatcher = TaskDispatcher(
                reminder_handler=self.reminder_handler,
                link_handler=self.link_processor,
                tag_handler=self.tag_handler
            )
            logger.info("✅ 任务分发器已初始化")

            # 8. 初始化消息聚合器
            logger.info("🔧 初始化消息聚合器...")
            aggregator_config = self.config.get('aggregator', {})
            self.message_aggregator = MessageAggregator(
                aggregator_config,
                self.ai_analyzer,
                self.task_dispatcher
            )
            logger.info(f"✅ 消息聚合器已初始化: window_timeout={aggregator_config.get('window_timeout', 5)}秒")

            logger.info("=" * 60)
            logger.info("🎉 所有智能功能组件初始化完成！")
            logger.info("=" * 60)

        except Exception as e:
            logger.error(f"❌ 智能功能组件初始化失败: {e}", exc_info=True)
            self.enable_smart_features = False

    async def init_database(self):
        '''初始化数据库表结构'''
        try:
            logger.info("[数据库初始化] 开始初始化基础表...")
            conn = self.db_manager.get_connection()
            cursor = conn.cursor()

            # 创建用户表
            logger.info("[数据库初始化] 创建用户表...")
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS users (
                    user_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
                    wx_id VARCHAR(100) UNIQUE NOT NULL,
                    nickname VARCHAR(100),
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    INDEX idx_wx_id (wx_id)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
            ''')

            # 创建会话表
            logger.info("[数据库初始化] 创建会话表...")
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS conversations (
                    conversation_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
                    conversation_type ENUM('single', 'group') NOT NULL,
                    conversation_name VARCHAR(200),
                    wx_chatroom_id VARCHAR(100) UNIQUE,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    INDEX idx_wx_chatroom_id (wx_chatroom_id)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
            ''')

            # 创建消息表
            logger.info("[数据库初始化] 创建消息表...")
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS messages (
                    msg_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
                    conversation_id BIGINT UNSIGNED NOT NULL,
                    sender_id BIGINT UNSIGNED NOT NULL,
                    msg_type SMALLINT NOT NULL COMMENT '1文本|3图片|34语音',
                    content TEXT,
                    media_file_id BIGINT UNSIGNED,
                    raw_message JSON COMMENT '原始消息JSON',
                    create_time TIMESTAMP NOT NULL,
                    INDEX idx_conversation_time (conversation_id, create_time DESC),
                    INDEX idx_sender_time (sender_id, create_time DESC),
                    FULLTEXT INDEX ft_content (content) WITH PARSER ngram
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
            ''')

            # 创建媒体文件表
            logger.info("[数据库初始化] 创建媒体文件表...")
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS media_files (
                    file_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
                    file_type ENUM('image', 'audio', 'video', 'file') NOT NULL,
                    original_format VARCHAR(20),
                    file_path VARCHAR(500) NOT NULL,
                    original_path VARCHAR(500),
                    file_size BIGINT UNSIGNED,
                    duration INT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    INDEX idx_file_type (file_type)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
            ''')

            conn.commit()
            cursor.close()
            conn.close()
            logger.info("✅ 基础数据库表初始化完成")

            # 新增：初始化扩展表（提醒、标签、链接等）
            if self.enable_smart_features:
                await init_extended_tables(self.db_config)
                logger.info("✅ 扩展数据库表初始化完成")

        except Exception as e:
            logger.error(f"[数据库初始化] 数据库初始化失败: {e}", exc_info=True)

    @filter.event_message_type(filter.EventMessageType.ALL)
    @filter.platform_adapter_type(filter.PlatformAdapterType.WECHATPADPRO)
    async def save_message(self, event: AstrMessageEvent, *args, **kwargs):
        '''监听所有微信消息并保存'''
        try:
            logger.info(f"📨 收到消息: session={event.message_obj.session_id[:30]}..., sender={event.message_obj.sender.nickname}")

            # 1. 保存到历史记录数据库（现有功能）
            await self._save_to_history(event)

            # 2. 新增：发送到消息聚合器进行AI分析（白名单控制）
            if self.enable_smart_features and hasattr(self, 'message_aggregator'):
                receiver_id = event.message_obj.self_id  # 接收者ID（机器人账号）
                session_id = event.message_obj.session_id

                # 检查是否启用白名单模式
                if self.smart_whitelist_mode:
                    logger.info(f"🔍 白名单模式已启用，检查会话: receiver={receiver_id}, session={session_id[:30]}...")
                    # 白名单模式：只分析白名单会话
                    if await self.db_manager.is_in_whitelist(receiver_id, session_id):
                        logger.info(f"✅ 会话在白名单中，触发AI分析")
                        await self.message_aggregator.add_message(event)
                    else:
                        logger.info(f"⏭️ 会话不在白名单中，跳过AI分析")
                else:
                    logger.debug(f"🌐 非白名单模式，所有消息触发AI分析")
                    # 非白名单模式：分析所有会话
                    await self.message_aggregator.add_message(event)

        except Exception as e:
            logger.error(f"❌ 处理消息失败: {e}", exc_info=True)

    async def _save_to_history(self, event: AstrMessageEvent):
        '''保存消息到历史记录（原有功能）'''
        try:
            # 获取消息信息
            msg_obj = event.message_obj
            sender_id = msg_obj.sender.user_id
            sender_nickname = msg_obj.sender.nickname
            session_id = msg_obj.session_id
            message_str = msg_obj.message_str
            timestamp = datetime.fromtimestamp(msg_obj.timestamp)

            # 保存用户信息
            user_db_id = await self.save_user(sender_id, sender_nickname)

            # 保存会话信息
            conv_type = 'group' if '@chatroom' in session_id else 'single'
            conv_db_id = await self.save_conversation(session_id, conv_type)

            # 处理消息内容
            media_file_id = None
            msg_type = 1  # 默认文本

            for component in msg_obj.message:
                if isinstance(component, Image):
                    # 保存图片
                    msg_type = 3
                    if self.save_images:
                        media_file_id = await self.save_image(event, component)
                elif isinstance(component, Record):
                    # 保存语音
                    msg_type = 34
                    if self.save_voices:
                        media_file_id = await self.save_voice(component)

            # 保存消息记录
            await self.save_message_to_db(
                conv_db_id,
                user_db_id,
                msg_type,
                message_str,
                media_file_id,
                timestamp,
                json.dumps(msg_obj.raw_message, ensure_ascii=False)
            )

        except Exception as e:
            logger.error(f"保存消息到历史记录失败: {e}", exc_info=True)

    async def save_user(self, wx_id: str, nickname: str) -> int:
        '''保存用户信息，返回数据库ID（使用缓存）'''
        logger.info(f"👤 保存用户信息: wx_id={wx_id}, nickname={nickname}")

        # 先查缓存
        user_id = await self.db_manager.get_user_id(wx_id)
        if user_id:
            logger.info(f"✅ 用户缓存命中，跳过数据库操作，直接返回 ID={user_id}")
            # 即使缓存命中，也更新昵称（可能变化）
            conn = self.db_manager.get_connection()
            cursor = conn.cursor()
            cursor.execute('UPDATE users SET nickname = %s WHERE wx_id = %s', (nickname, wx_id))
            conn.commit()
            cursor.close()
            conn.close()
            logger.debug(f"👤 用户昵称已更新: {nickname}")
            return user_id

        # 缓存未命中 - 插入数据库
        logger.info(f"👤 用户缓存未命中，开始插入数据库...")
        conn = self.db_manager.get_connection()
        cursor = conn.cursor()

        cursor.execute('''
            INSERT INTO users (wx_id, nickname)
            VALUES (%s, %s)
            ON DUPLICATE KEY UPDATE nickname = %s
        ''', (wx_id, nickname, nickname))

        cursor.execute('SELECT user_id FROM users WHERE wx_id = %s', (wx_id,))
        user_id = cursor.fetchone()[0]

        conn.commit()
        cursor.close()
        conn.close()

        # 缓存结果
        self.db_manager.cache_user_id(wx_id, user_id)
        logger.info(f"✅ 用户已保存并缓存，ID={user_id}")
        return user_id

    async def save_conversation(self, wx_chatroom_id: str, conv_type: str) -> int:
        '''保存会话信息（使用缓存）'''
        logger.info(f"💬 保存会话信息: chatroom_id={wx_chatroom_id[:30]}..., type={conv_type}")

        # 先查缓存
        conv_id = await self.db_manager.get_conversation_id(wx_chatroom_id)
        if conv_id:
            logger.info(f"✅ 会话缓存命中，跳过数据库操作，直接返回 ID={conv_id}")
            return conv_id

        # 缓存未命中 - 插入数据库
        logger.info(f"💬 会话缓存未命中，开始插入数据库...")
        conn = self.db_manager.get_connection()
        cursor = conn.cursor()

        cursor.execute('''
            INSERT INTO conversations (wx_chatroom_id, conversation_type)
            VALUES (%s, %s)
            ON DUPLICATE KEY UPDATE conversation_type = %s
        ''', (wx_chatroom_id, conv_type, conv_type))

        cursor.execute('SELECT conversation_id FROM conversations WHERE wx_chatroom_id = %s', (wx_chatroom_id,))
        conv_id = cursor.fetchone()[0]

        conn.commit()
        cursor.close()
        conn.close()

        # 缓存结果
        self.db_manager.cache_conversation_id(wx_chatroom_id, conv_id)
        logger.info(f"✅ 会话已保存并缓存，ID={conv_id}")
        return conv_id

    async def save_image(self, event: AstrMessageEvent, image_component: Image) -> int:
        '''保存图片文件（使用适配器下载的完整图片）'''
        logger.info(f"🖼️ 开始保存图片...")

        # 按日期组织存储
        now = datetime.now()
        save_dir = os.path.join(
            self.media_base_path,
            'images',
            str(now.year),
            f'{now.month:02d}'
        )
        os.makedirs(save_dir, exist_ok=True)

        dest_path = None

        try:
            # 使用官方的 convert_to_base64() 方法，会自动去掉 base64:// 前缀
            base64_str = await image_component.convert_to_base64()

            # 解码Base64数据
            image_bytes = base64.b64decode(base64_str)

            # 生成唯一文件名
            filename = f"{int(now.timestamp() * 1000)}_{uuid.uuid4().hex[:8]}.jpg"
            dest_path = os.path.join(save_dir, filename)

            # 保存图片文件
            with open(dest_path, 'wb') as f:
                f.write(image_bytes)

            logger.info(f"✅ 图片已保存到本地: {dest_path} ({len(image_bytes)} bytes)")

        except Exception as e:
            logger.error(f"❌ 图片保存失败: {e}", exc_info=True)
            dest_path = ""

        # 保存到数据库（使用连接池）
        logger.debug(f"🖼️ 开始将图片信息写入数据库...")
        conn = self.db_manager.get_connection()
        cursor = conn.cursor()

        file_size = os.path.getsize(dest_path) if dest_path and os.path.exists(dest_path) else 0

        cursor.execute('''
            INSERT INTO media_files (file_type, file_path, file_size, original_format)
            VALUES (%s, %s, %s, %s)
        ''', ('image', dest_path or '', file_size, 'jpg'))

        file_id = cursor.lastrowid

        conn.commit()
        cursor.close()
        conn.close()

        logger.info(f"✅ 图片信息已写入数据库，file_id={file_id}")
        return file_id

    async def save_voice(self, record_component: Record) -> int:
        '''保存语音文件（原始SILK格式）'''
        silk_path = record_component.file
        logger.info(f"🎤 开始保存语音: {silk_path}")

        # 按日期组织存储
        now = datetime.now()
        save_dir = os.path.join(
            self.media_base_path,
            'voices',
            str(now.year),
            f'{now.month:02d}'
        )
        os.makedirs(save_dir, exist_ok=True)

        # 直接复制SILK文件
        filename = os.path.basename(silk_path)
        dest_path = os.path.join(save_dir, filename)

        try:
            shutil.copy(silk_path, dest_path)
            logger.info(f"✅ 语音已保存到本地(原始格式): {dest_path}")
        except Exception as e:
            logger.error(f"❌ 语音保存失败: {e}", exc_info=True)
            dest_path = silk_path

        # 保存到数据库（使用连接池）
        logger.debug(f"🎤 开始将语音信息写入数据库...")
        conn = self.db_manager.get_connection()
        cursor = conn.cursor()

        file_size = os.path.getsize(dest_path) if os.path.exists(dest_path) else 0

        cursor.execute('''
            INSERT INTO media_files
            (file_type, file_path, original_path, file_size, original_format)
            VALUES (%s, %s, %s, %s, %s)
        ''', ('audio', dest_path, silk_path, file_size, 'silk'))

        file_id = cursor.lastrowid

        conn.commit()
        cursor.close()
        conn.close()

        logger.info(f"✅ 语音信息已写入数据库，file_id={file_id}")
        return file_id

    async def save_message_to_db(self, conv_id, user_id, msg_type, content, media_file_id, create_time, raw_message):
        '''保存消息记录（使用连接池）'''
        logger.info(f"💾 保存消息记录: conv_id={conv_id}, user_id={user_id}, msg_type={msg_type}")

        conn = self.db_manager.get_connection()
        cursor = conn.cursor()

        cursor.execute('''
            INSERT INTO messages
            (conversation_id, sender_id, msg_type, content, media_file_id, raw_message, create_time)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
        ''', (conv_id, user_id, msg_type, content, media_file_id, raw_message, create_time))

        msg_id = cursor.lastrowid

        conn.commit()
        cursor.close()
        conn.close()

        logger.info(f"✅ 消息记录已保存，msg_id={msg_id}")


    @filter.command("search")
    async def search_history(self, event: AstrMessageEvent, keyword: str):
        '''搜索聊天记录

        Args:
            keyword(str): 搜索关键词
        '''
        logger.info(f"🔍 搜索聊天记录: keyword={keyword}")

        conn = self.db_manager.get_connection()
        cursor = conn.cursor(dictionary=True)

        # 全文搜索
        cursor.execute('''
            SELECT m.content, u.nickname, m.create_time
            FROM messages m
            JOIN users u ON m.sender_id = u.user_id
            WHERE MATCH(m.content) AGAINST(%s IN BOOLEAN MODE)
            ORDER BY m.create_time DESC
            LIMIT 10
        ''', (keyword,))

        results = cursor.fetchall()
        cursor.close()
        conn.close()

        logger.info(f"✅ 搜索完成，找到{len(results)}条记录")

        if results:
            reply = f"找到 {len(results)} 条记录：\n\n"
            for r in results:
                reply += f"[{r['create_time']}] {r['nickname']}: {r['content'][:50]}...\n"
            yield event.plain_result(reply)
        else:
            yield event.plain_result("未找到相关记录")

    @filter.command("stats")
    async def show_stats(self, event: AstrMessageEvent):
        '''显示聊天统计信息'''
        logger.info(f"📊 查询聊天统计信息...")

        conn = self.db_manager.get_connection()
        cursor = conn.cursor()

        cursor.execute('SELECT COUNT(*) FROM messages')
        total_msgs = cursor.fetchone()[0]

        cursor.execute('SELECT COUNT(*) FROM users')
        total_users = cursor.fetchone()[0]

        cursor.execute('SELECT COUNT(*) FROM media_files WHERE file_type = "image"')
        total_images = cursor.fetchone()[0]

        cursor.execute('SELECT COUNT(*) FROM media_files WHERE file_type = "audio"')
        total_voices = cursor.fetchone()[0]

        cursor.close()
        conn.close()

        logger.info(f"✅ 统计信息查询完成: 消息{total_msgs}条, 用户{total_users}人, 图片{total_images}张, 语音{total_voices}条")

        stats = f"""📊 聊天记录统计

💬 总消息数: {total_msgs}
👥 总用户数: {total_users}
🖼️ 图片数: {total_images}
🎤 语音数: {total_voices}
"""
        yield event.plain_result(stats)

    # 新增：标签管理命令
    @filter.command("tag_stats")
    async def show_tag_stats(self, event: AstrMessageEvent, top: int = 20):
        '''查看标签统计

        Args:
            top(int): 显示Top N，默认20
        '''
        logger.info(f"🏷️ 查询标签统计，Top {top}")

        try:
            conn = self.db_manager.get_connection()
            cursor = conn.cursor(dictionary=True)

            cursor.execute('''
                SELECT display_name, usage_count, last_used_at
                FROM tags
                ORDER BY usage_count DESC
                LIMIT %s
            ''', (top,))

            tags = cursor.fetchall()
            cursor.close()
            conn.close()

            logger.info(f"✅ 标签统计查询完成，共{len(tags)}个标签")

            if not tags:
                yield event.plain_result("暂无标签数据")
                return

            result = f"📊 标签使用统计 (Top {top})\n\n"
            for i, tag in enumerate(tags, 1):
                last_used = tag['last_used_at'].strftime('%Y-%m-%d') if tag['last_used_at'] else '从未'
                result += f"{i}. {tag['display_name']} - 使用{tag['usage_count']}次 (最后使用: {last_used})\n"

            yield event.plain_result(result)

        except Exception as e:
            logger.error(f"❌ 查看标签统计失败: {e}", exc_info=True)
            yield event.plain_result(f"❌ 查看失败: {str(e)}")

    @filter.command("tag_merge")
    async def merge_tags(self, event: AstrMessageEvent, source: str, target: str):
        '''合并标签

        Args:
            source(str): 源标签（将被合并）
            target(str): 目标标签（合并到这里）
        '''
        logger.info(f"🔀 开始合并标签: {source} → {target}")

        try:
            conn = self.db_manager.get_connection()
            cursor = conn.cursor(dictionary=True)

            # 查询标签ID
            cursor.execute('SELECT id FROM tags WHERE tag_name = %s', (source,))
            source_tag = cursor.fetchone()

            cursor.execute('SELECT id FROM tags WHERE tag_name = %s', (target,))
            target_tag = cursor.fetchone()

            if not source_tag or not target_tag:
                yield event.plain_result("❌ 标签不存在")
                cursor.close()
                conn.close()
                logger.warning(f"⚠️ 标签不存在: source={source}, target={target}")
                return

            logger.info(f"🔀 标签ID: source={source_tag['id']}, target={target_tag['id']}")

            # 迁移所有关联内容
            cursor.execute('''
                UPDATE content_tags
                SET tag_id = %s
                WHERE tag_id = %s
            ''', (target_tag['id'], source_tag['id']))
            affected = cursor.rowcount

            # 删除源标签
            cursor.execute('DELETE FROM tags WHERE id = %s', (source_tag['id'],))

            conn.commit()
            cursor.close()
            conn.close()

            # 失效标签缓存
            self.db_manager.invalidate_tag_cache()

            logger.info(f"✅ 标签合并完成，迁移了{affected}条关联记录")
            yield event.plain_result(f"✅ 已将标签'{source}'合并到'{target}'")

        except Exception as e:
            logger.error(f"❌ 合并标签失败: {e}", exc_info=True)
            yield event.plain_result(f"❌ 合并失败: {str(e)}")

    @filter.command("tag_alias")
    async def add_tag_alias(self, event: AstrMessageEvent, tag: str, alias: str):
        '''添加标签别名

        Args:
            tag(str): 标准标签
            alias(str): 别名
        '''
        logger.info(f"🔗 添加标签别名: {tag} → {alias}")

        try:
            conn = self.db_manager.get_connection()
            cursor = conn.cursor(dictionary=True)

            cursor.execute('SELECT id FROM tags WHERE tag_name = %s', (tag,))
            tag_info = cursor.fetchone()

            if not tag_info:
                yield event.plain_result(f"❌ 标签'{tag}'不存在")
                cursor.close()
                conn.close()
                logger.warning(f"⚠️ 标签不存在: {tag}")
                return

            logger.info(f"🔗 标签ID: {tag_info['id']}")

            cursor.execute('''
                INSERT INTO tag_aliases (tag_id, alias_name)
                VALUES (%s, %s)
            ''', (tag_info['id'], alias))

            conn.commit()
            cursor.close()
            conn.close()

            # 失效标签缓存
            self.db_manager.invalidate_tag_cache()

            logger.info(f"✅ 别名添加成功")
            yield event.plain_result(f"✅ 已为标签'{tag}'添加别名'{alias}'")

        except Exception as e:
            logger.error(f"❌ 添加别名失败: {e}", exc_info=True)
            yield event.plain_result(f"❌ 添加失败: {str(e)}")

    @filter.command("tag_suggestions")
    async def show_merge_suggestions(self, event: AstrMessageEvent):
        '''查看标签合并建议'''
        logger.info(f"💡 查询标签合并建议...")

        try:
            conn = self.db_manager.get_connection()
            cursor = conn.cursor(dictionary=True)

            cursor.execute('''
                SELECT s.*, st.display_name as source_name, tt.display_name as target_name
                FROM tag_merge_suggestions s
                JOIN tags st ON s.source_tag_id = st.id
                JOIN tags tt ON s.target_tag_id = tt.id
                WHERE s.status = 'pending'
                ORDER BY s.similarity_score DESC
                LIMIT 10
            ''')

            suggestions = cursor.fetchall()
            cursor.close()
            conn.close()

            logger.info(f"✅ 合并建议查询完成，共{len(suggestions)}条")

            if not suggestions:
                yield event.plain_result("✅ 暂无合并建议")
                return

            result = "🔀 标签合并建议\n\n"
            for i, s in enumerate(suggestions, 1):
                result += (
                    f"{i}. '{s['source_name']}' → '{s['target_name']}'\n"
                    f"   相似度: {s['similarity_score']:.2f}\n"
                    f"   原因: {s['reason']}\n\n"
                )

            yield event.plain_result(result)

        except Exception as e:
            logger.error(f"❌ 查看合并建议失败: {e}", exc_info=True)
            yield event.plain_result(f"❌ 查看失败: {str(e)}")

    async def _is_in_whitelist(self, receiver_id: str, session_id: str) -> bool:
        """检查会话是否在白名单中（多账号支持）- 已废弃，使用db_manager.is_in_whitelist"""
        # 直接调用db_manager的方法
        return await self.db_manager.is_in_whitelist(receiver_id, session_id)

    @filter.command("session_id")
    async def show_session_id(self, event: AstrMessageEvent):
        """显示当前会话信息"""
        receiver_id = event.message_obj.self_id
        session_id = event.message_obj.session_id
        sender_id = event.message_obj.sender.user_id

        # 判断会话类型
        if '@chatroom' in session_id:
            session_type = "群聊"
        else:
            session_type = "私聊"

        # 检查是否在白名单中
        in_whitelist = await self._is_in_whitelist(receiver_id, session_id)
        whitelist_status = "✅ 已启用" if in_whitelist else "❌ 未启用"

        result = f"""📋 会话信息

接收者ID (机器人): {receiver_id}
会话ID: {session_id}
会话类型: {session_type}
发送者ID: {sender_id}
智能分析: {whitelist_status}

提示：使用 /smart_add 将当前会话加入白名单"""

        yield event.plain_result(result)

    @filter.command("smart_add")
    async def add_to_whitelist(self, event: AstrMessageEvent, name: str = ""):
        """将当前会话加入智能功能白名单（多账号支持）

        Args:
            name(str): 会话备注名（可选）
        """
        logger.info(f"➕ 添加会话到白名单: name={name}")

        try:
            receiver_id = event.message_obj.self_id
            session_id = event.message_obj.session_id
            sender_id = event.message_obj.sender.user_id

            logger.info(f"➕ 会话信息: receiver={receiver_id}, session={session_id[:30]}..., added_by={sender_id}")

            conn = self.db_manager.get_connection()
            cursor = conn.cursor()

            # 检查是否已存在
            cursor.execute('''
                SELECT COUNT(*) FROM smart_whitelist
                WHERE receiver_id = %s AND session_id = %s
            ''', (receiver_id, session_id))
            if cursor.fetchone()[0] > 0:
                logger.warning(f"⚠️ 会话已在白名单中")
                yield event.plain_result("⚠️ 当前会话已在白名单中")
                cursor.close()
                conn.close()
                return

            # 添加到白名单
            cursor.execute('''
                INSERT INTO smart_whitelist (receiver_id, session_id, session_name, added_by)
                VALUES (%s, %s, %s, %s)
            ''', (receiver_id, session_id, name or session_id, sender_id))

            conn.commit()
            cursor.close()
            conn.close()

            # 失效白名单缓存
            self.db_manager.invalidate_whitelist_cache()

            logger.info(f"✅ 会话已添加到白名单")
            yield event.plain_result(f"""✅ 已将当前会话加入智能功能白名单

机器人账号: {receiver_id}
会话ID: {session_id}
备注名: {name or '(无)'}""")

        except Exception as e:
            logger.error(f"❌ 添加白名单失败: {e}", exc_info=True)
            yield event.plain_result(f"❌ 添加失败: {str(e)}")

    @filter.command("smart_remove")
    async def remove_from_whitelist(self, event: AstrMessageEvent):
        """将当前会话从智能功能白名单移除（多账号支持）"""
        logger.info(f"➖ 从白名单移除会话")

        try:
            receiver_id = event.message_obj.self_id
            session_id = event.message_obj.session_id

            logger.info(f"➖ 会话信息: receiver={receiver_id}, session={session_id[:30]}...")

            conn = self.db_manager.get_connection()
            cursor = conn.cursor()

            cursor.execute('''
                DELETE FROM smart_whitelist
                WHERE receiver_id = %s AND session_id = %s
            ''', (receiver_id, session_id))
            affected = cursor.rowcount

            conn.commit()
            cursor.close()
            conn.close()

            # 失效白名单缓存
            self.db_manager.invalidate_whitelist_cache()

            if affected > 0:
                logger.info(f"✅ 会话已从白名单移除")
                yield event.plain_result(f"""✅ 已将当前会话从白名单移除

机器人账号: {receiver_id}
会话ID: {session_id}""")
            else:
                logger.warning(f"⚠️ 会话不在白名单中")
                yield event.plain_result("⚠️ 当前会话不在白名单中")

        except Exception as e:
            logger.error(f"❌ 移除白名单失败: {e}", exc_info=True)
            yield event.plain_result(f"❌ 移除失败: {str(e)}")

    @filter.command("smart_list")
    async def list_whitelist(self, event: AstrMessageEvent):
        """查看智能功能白名单列表（按机器人账号分组）"""
        logger.info(f"📋 查询白名单列表")

        try:
            conn = self.db_manager.get_connection()
            cursor = conn.cursor(dictionary=True)

            cursor.execute('''
                SELECT receiver_id, session_id, session_name, added_by, added_at
                FROM smart_whitelist
                ORDER BY receiver_id, added_at DESC
            ''')

            sessions = cursor.fetchall()
            cursor.close()
            conn.close()

            logger.info(f"✅ 白名单查询完成，共{len(sessions)}个会话")

            if not sessions:
                yield event.plain_result("📋 智能功能白名单为空\n\n使用 /smart_add 添加当前会话")
                return

            # 按机器人账号分组
            grouped = {}
            for sess in sessions:
                receiver = sess['receiver_id']
                if receiver not in grouped:
                    grouped[receiver] = []
                grouped[receiver].append(sess)

            result = f"📋 智能功能白名单 (共{len(sessions)}个会话)\n\n"

            for receiver_id, group in grouped.items():
                result += f"🤖 机器人账号: {receiver_id}\n"
                for i, sess in enumerate(group, 1):
                    added_time = sess['added_at'].strftime('%Y-%m-%d %H:%M')
                    result += f"  {i}. {sess['session_name']}\n"
                    result += f"     会话ID: {sess['session_id']}\n"
                    result += f"     添加时间: {added_time}\n\n"

            result += "提示：在对应会话中使用 /smart_remove 移除"

            yield event.plain_result(result)

        except Exception as e:
            logger.error(f"❌ 查看白名单失败: {e}", exc_info=True)
            yield event.plain_result(f"❌ 查看失败: {str(e)}")

    async def terminate(self):
        '''插件卸载'''
        logger.info("正在卸载智能消息收集插件...")

        # 停止调度器
        if hasattr(self, 'scheduler') and self.scheduler:
            try:
                self.scheduler.shutdown(wait=False)
                logger.info("定时调度器已停止")
            except Exception as e:
                logger.error(f"停止调度器失败: {e}")

        logger.info("智能消息收集插件已卸载")
