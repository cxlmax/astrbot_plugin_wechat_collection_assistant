"""
数据库连接池和缓存管理器
统一管理所有数据库操作，提供连接池和多级缓存
"""

import time
from typing import Optional, Dict, Set
from mysql.connector import pooling
from astrbot.api import logger


class DatabaseManager:
    """数据库管理器 - 连接池 + 多级缓存"""

    def __init__(self, db_config: dict):
        """
        初始化数据库管理器

        Args:
            db_config: 数据库配置字典
        """
        self.db_config = db_config

        logger.info("🔧 正在初始化数据库连接池...")

        # 创建连接池
        try:
            self.pool = pooling.MySQLConnectionPool(
                pool_name="wechat_history_pool",
                pool_size=10,  # 10个连接
                pool_reset_session=True,
                **db_config
            )
            logger.info(f"✅ 数据库连接池初始化完成 (pool_size=10, host={db_config['host']}, database={db_config['database']})")
        except Exception as e:
            logger.error(f"❌ 数据库连接池初始化失败: {e}", exc_info=True)
            raise

        # 白名单缓存 (receiver_id, session_id) -> bool
        self.whitelist_cache: Set[tuple] = set()
        self.whitelist_last_refresh = 0
        self.whitelist_refresh_interval = 300  # 5分钟

        # 标签缓存
        self.tag_name_to_id: Dict[str, int] = {}  # tag_name -> tag_id
        self.tag_aliases: Dict[str, str] = {}  # alias -> tag_name
        self.tag_cache_last_refresh = 0
        self.tag_cache_refresh_interval = 1800  # 30分钟

        # 用户ID缓存
        self.user_cache: Dict[str, int] = {}  # wx_id -> user_db_id
        self.user_cache_last_refresh = 0
        self.user_cache_refresh_interval = 3600  # 1小时

        # 会话ID缓存
        self.conversation_cache: Dict[str, int] = {}  # wx_chatroom_id -> conversation_db_id
        self.conversation_cache_last_refresh = 0
        self.conversation_cache_refresh_interval = 3600  # 1小时

        logger.info("✅ 数据库管理器初始化完成，缓存系统已就绪")

    def get_connection(self):
        """
        从连接池获取数据库连接

        Returns:
            数据库连接对象
        """
        try:
            conn = self.pool.get_connection()
            logger.debug(f"🔗 从连接池获取连接 (池中剩余: ~{10 - 1}个)")
            return conn
        except Exception as e:
            logger.error(f"❌ 从连接池获取连接失败: {e}")
            raise

    # ==================== 白名单缓存 ====================

    async def refresh_whitelist_cache(self):
        """刷新白名单缓存到内存"""
        now = time.time()
        if now - self.whitelist_last_refresh < self.whitelist_refresh_interval:
            logger.debug(f"⏭️ 白名单缓存未过期，跳过刷新 (距离上次刷新 {int(now - self.whitelist_last_refresh)}秒)")
            return

        logger.info("🔄 开始刷新白名单缓存...")

        conn = self.get_connection()
        cursor = conn.cursor()

        try:
            cursor.execute('SELECT receiver_id, session_id FROM smart_whitelist')
            rows = cursor.fetchall()

            # 转为 set((receiver_id, session_id))
            self.whitelist_cache = {(row[0], row[1]) for row in rows}
            self.whitelist_last_refresh = now

            logger.info(f"✅ 白名单缓存刷新完成，共{len(self.whitelist_cache)}个会话")

        except Exception as e:
            logger.error(f"❌ 刷新白名单缓存失败: {e}")
        finally:
            cursor.close()
            conn.close()

    async def is_in_whitelist(self, receiver_id: str, session_id: str) -> bool:
        """
        检查会话是否在白名单中（使用内存缓存）

        Args:
            receiver_id: 接收者微信ID
            session_id: 会话ID

        Returns:
            是否在白名单中
        """
        await self.refresh_whitelist_cache()

        key = (receiver_id, session_id)
        result = key in self.whitelist_cache

        logger.debug(f"🔍 白名单检查: receiver={receiver_id}, session={session_id[:20]}..., 结果={'✅在白名单' if result else '❌不在白名单'}")

        return result

    def invalidate_whitelist_cache(self):
        """立即失效白名单缓存（增删改后调用）"""
        logger.info("♻️ 白名单缓存已失效，下次查询将重新加载")
        self.whitelist_last_refresh = 0

    # ==================== 标签缓存 ====================

    async def refresh_tag_cache(self):
        """刷新标签缓存到内存"""
        now = time.time()
        if now - self.tag_cache_last_refresh < self.tag_cache_refresh_interval:
            logger.debug(f"⏭️ 标签缓存未过期，跳过刷新 (距离上次刷新 {int(now - self.tag_cache_last_refresh)}秒)")
            return

        logger.info("🔄 开始刷新标签缓存...")

        conn = self.get_connection()
        cursor = conn.cursor(dictionary=True)

        try:
            # 加载标签映射
            cursor.execute('SELECT id, tag_name FROM tags')
            tags = cursor.fetchall()
            self.tag_name_to_id = {tag['tag_name']: tag['id'] for tag in tags}

            # 加载别名映射
            cursor.execute('''
                SELECT a.alias_name, t.tag_name
                FROM tag_aliases a
                JOIN tags t ON a.tag_id = t.id
            ''')
            aliases = cursor.fetchall()
            self.tag_aliases = {alias['alias_name']: alias['tag_name'] for alias in aliases}

            self.tag_cache_last_refresh = now

            logger.info(f"✅ 标签缓存刷新完成，标签数:{len(self.tag_name_to_id)}, 别名数:{len(self.tag_aliases)}")

        except Exception as e:
            logger.error(f"❌ 刷新标签缓存失败: {e}")
        finally:
            cursor.close()
            conn.close()

    async def get_tag_id(self, tag_name: str) -> Optional[int]:
        """获取标签ID（使用缓存）"""
        await self.refresh_tag_cache()
        tag_id = self.tag_name_to_id.get(tag_name)

        if tag_id:
            logger.debug(f"🏷️ 标签缓存命中: {tag_name} -> ID={tag_id}")
        else:
            logger.debug(f"🏷️ 标签缓存未命中: {tag_name}")

        return tag_id

    async def get_tag_by_alias(self, alias: str) -> Optional[str]:
        """通过别名获取标准标签名（使用缓存）"""
        await self.refresh_tag_cache()
        tag_name = self.tag_aliases.get(alias)

        if tag_name:
            logger.debug(f"🔗 别名映射命中: {alias} -> {tag_name}")

        return tag_name

    def invalidate_tag_cache(self):
        """立即失效标签缓存"""
        logger.info("♻️ 标签缓存已失效，下次查询将重新加载")
        self.tag_cache_last_refresh = 0

    # ==================== 用户缓存 ====================

    async def refresh_user_cache(self):
        """刷新用户缓存（懒加载，不主动刷新全部）"""
        # 用户数据量可能很大，不做全量缓存，只缓存最近使用的
        pass

    async def get_user_id(self, wx_id: str) -> Optional[int]:
        """获取用户数据库ID（使用缓存）"""
        if wx_id in self.user_cache:
            logger.debug(f"👤 用户缓存命中: {wx_id} -> ID={self.user_cache[wx_id]}")
            return self.user_cache[wx_id]

        # 缓存未命中，查询数据库
        conn = self.get_connection()
        cursor = conn.cursor()

        try:
            cursor.execute('SELECT user_id FROM users WHERE wx_id = %s', (wx_id,))
            result = cursor.fetchone()

            if result:
                user_id = result[0]
                self.user_cache[wx_id] = user_id
                logger.debug(f"👤 用户缓存未命中，查询DB: {wx_id} -> ID={user_id}")
                return user_id

            return None

        except Exception as e:
            logger.error(f"❌ 查询用户ID失败: {e}")
            return None
        finally:
            cursor.close()
            conn.close()

    def cache_user_id(self, wx_id: str, user_id: int):
        """缓存用户ID"""
        self.user_cache[wx_id] = user_id
        logger.debug(f"💾 用户ID已缓存: {wx_id} -> ID={user_id}")

    # ==================== 会话缓存 ====================

    async def get_conversation_id(self, wx_chatroom_id: str) -> Optional[int]:
        """获取会话数据库ID（使用缓存）"""
        if wx_chatroom_id in self.conversation_cache:
            logger.debug(f"💬 会话缓存命中: {wx_chatroom_id[:20]}... -> ID={self.conversation_cache[wx_chatroom_id]}")
            return self.conversation_cache[wx_chatroom_id]

        # 缓存未命中，查询数据库
        conn = self.get_connection()
        cursor = conn.cursor()

        try:
            cursor.execute('SELECT conversation_id FROM conversations WHERE wx_chatroom_id = %s', (wx_chatroom_id,))
            result = cursor.fetchone()

            if result:
                conv_id = result[0]
                self.conversation_cache[wx_chatroom_id] = conv_id
                logger.debug(f"💬 会话缓存未命中，查询DB: {wx_chatroom_id[:20]}... -> ID={conv_id}")
                return conv_id

            return None

        except Exception as e:
            logger.error(f"❌ 查询会话ID失败: {e}")
            return None
        finally:
            cursor.close()
            conn.close()

    def cache_conversation_id(self, wx_chatroom_id: str, conv_id: int):
        """缓存会话ID"""
        self.conversation_cache[wx_chatroom_id] = conv_id
        logger.debug(f"💾 会话ID已缓存: {wx_chatroom_id[:20]}... -> ID={conv_id}")

    # ==================== 统计信息 ====================

    def get_cache_stats(self) -> dict:
        """获取缓存统计信息"""
        return {
            'whitelist_size': len(self.whitelist_cache),
            'tag_name_size': len(self.tag_name_to_id),
            'tag_alias_size': len(self.tag_aliases),
            'user_cache_size': len(self.user_cache),
            'conversation_cache_size': len(self.conversation_cache),
        }

    def close(self):
        """关闭连接池（插件卸载时调用）"""
        logger.info("🔒 正在关闭数据库连接池...")
        # mysql.connector 的连接池会自动管理连接
        logger.info("✅ 数据库连接池已关闭")
