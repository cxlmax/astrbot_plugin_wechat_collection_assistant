"""
标签规范化器+管理器+处理器 (完整实现)

由于这三个模块紧密相关，合并在一个文件中实现
"""

import asyncio
import json
from typing import List, Dict, Optional, Tuple
from dataclasses import dataclass
from difflib import SequenceMatcher
import mysql.connector
from astrbot.api import logger

from ..storage.markdown_writer import MarkdownWriter


@dataclass
class TagInfo:
    """标签信息"""
    id: int
    tag_name: str
    display_name: str
    tag_type: str
    usage_count: int = 0


class TagNormalizer:
    """标签规范化器"""

    STOP_WORDS = {'推荐', '分享', '记录', '笔记', '相关', '有关', '关于'}

    SYNONYM_MAP = {
        'idea': 'inspiration',
        'creativity': 'inspiration',
        'software': 'tool',
        'app': 'tool',
        'study': 'learning',
        'knowledge': 'learning',
    }

    def __init__(self, db_manager):
        """初始化标签规范化器

        Args:
            db_manager: 数据库管理器实例（连接池+缓存）
        """
        self.db_manager = db_manager

    async def normalize(self, raw_tag: str) -> str:
        """规范化标签"""
        # 1. 基础清洗
        tag = raw_tag.strip().lower()

        # 2. 移除冗余词
        for stop_word in self.STOP_WORDS:
            tag = tag.replace(stop_word, '').strip()

        # 3. 查询同义词
        if tag in self.SYNONYM_MAP:
            tag = self.SYNONYM_MAP[tag]

        # 4. 查询数据库别名表
        tag = await self._query_alias(tag)

        return tag

    async def _query_alias(self, tag: str) -> str:
        """查询数据库别名表"""
        try:
            logger.info(f"[标签规范化器] 查询别名: tag={tag}")
            conn = self.db_manager.get_connection()
            cursor = conn.cursor(dictionary=True)

            cursor.execute('''
                SELECT t.tag_name FROM tags t
                JOIN tag_aliases a ON t.id = a.tag_id
                WHERE a.alias_name = %s
            ''', (tag,))

            result = cursor.fetchone()
            cursor.close()
            conn.close()

            if result:
                logger.info(f"[标签规范化器] 找到别名映射: {tag} -> {result['tag_name']}")
                return result['tag_name']

            logger.info(f"[标签规范化器] 未找到别名映射，使用原标签: {tag}")
            return tag

        except Exception as e:
            logger.error(f"[标签规范化器] 查询别名失败: {e}")
            return tag


class TagManager:
    """标签管理器"""

    def __init__(self, db_manager, normalizer: TagNormalizer):
        self.db_manager = db_manager
        self.normalizer = normalizer
        self.similarity_threshold = 0.85
        logger.info("[标签管理器] 初始化完成")

    async def process_tags(
        self,
        raw_tags: List[str],
        content_id: int,
        tagged_by: str = 'ai',
        confidence_scores: Optional[Dict[str, float]] = None
    ) -> List[TagInfo]:
        """处理标签流程"""
        processed_tags = []

        for raw_tag in raw_tags:
            # 1. 规范化
            normalized = await self.normalizer.normalize(raw_tag)

            # 2. 查询或创建标签
            tag_info = await self._get_or_create_tag(normalized, raw_tag)

            # 3. 关联到内容
            confidence = confidence_scores.get(raw_tag, 1.0) if confidence_scores else 1.0
            await self._link_tag_to_content(content_id, tag_info.id, confidence, tagged_by)

            # 4. 更新使用统计
            await self._increment_usage(tag_info.id)

            processed_tags.append(tag_info)

        # 5. 异步分析合并建议
        asyncio.create_task(self._analyze_merge_suggestions(processed_tags))

        return processed_tags

    async def _get_or_create_tag(self, tag_name: str, display_name: str) -> TagInfo:
        """获取或创建标签"""
        try:
            logger.info(f"[标签管理器] 获取或创建标签: tag_name={tag_name}, display_name={display_name}")
            conn = self.db_manager.get_connection()
            cursor = conn.cursor(dictionary=True)

            # 查询是否存在
            cursor.execute('SELECT * FROM tags WHERE tag_name = %s', (tag_name,))
            existing = cursor.fetchone()

            if existing:
                cursor.close()
                conn.close()
                logger.info(f"[标签管理器] 标签已存在，ID={existing['id']}")
                return TagInfo(**existing)

            # 不存在则创建
            logger.info(f"[标签管理器] 创建新标签: {tag_name}")
            cursor.execute('''
                INSERT INTO tags (tag_name, display_name, tag_type)
                VALUES (%s, %s, 'ai')
            ''', (tag_name, display_name))

            tag_id = cursor.lastrowid
            conn.commit()
            cursor.close()
            conn.close()

            logger.info(f"[标签管理器] 标签创建成功，ID={tag_id}")
            return TagInfo(
                id=tag_id,
                tag_name=tag_name,
                display_name=display_name,
                tag_type='ai',
                usage_count=0
            )

        except Exception as e:
            logger.error(f"[标签管理器] 获取或创建标签失败: {e}")
            return None

    async def _link_tag_to_content(
        self,
        content_id: int,
        tag_id: int,
        confidence: float,
        tagged_by: str
    ):
        """关联标签到内容"""
        try:
            logger.info(f"[标签管理器] 关联标签: content_id={content_id}, tag_id={tag_id}, confidence={confidence}")
            conn = self.db_manager.get_connection()
            cursor = conn.cursor()

            cursor.execute('''
                INSERT INTO content_tags (content_id, tag_id, confidence, tagged_by)
                VALUES (%s, %s, %s, %s)
                ON DUPLICATE KEY UPDATE confidence = %s
            ''', (content_id, tag_id, confidence, tagged_by, confidence))

            conn.commit()
            cursor.close()
            conn.close()
            logger.info(f"[标签管理器] 标签关联成功")

        except Exception as e:
            logger.error(f"[标签管理器] 关联标签失败: {e}")

    async def _increment_usage(self, tag_id: int):
        """增加标签使用次数"""
        try:
            logger.info(f"[标签管理器] 增加标签使用次数: tag_id={tag_id}")
            conn = self.db_manager.get_connection()
            cursor = conn.cursor()

            cursor.execute('''
                UPDATE tags
                SET usage_count = usage_count + 1, last_used_at = NOW()
                WHERE id = %s
            ''', (tag_id,))

            conn.commit()
            cursor.close()
            conn.close()
            logger.info(f"[标签管理器] 使用次数已更新")

        except Exception as e:
            logger.error(f"[标签管理器] 更新标签使用统计失败: {e}")

    async def _analyze_merge_suggestions(self, tags: List[TagInfo]):
        """分析标签合并建议"""
        try:
            for tag in tags:
                if tag.usage_count > 0:  # 跳过已有标签
                    continue

                similar_tags = await self._find_similar_tags(tag)

                for similar_tag, score in similar_tags:
                    if score > self.similarity_threshold:
                        await self._create_merge_suggestion(tag, similar_tag, score)

        except Exception as e:
            logger.error(f"分析合并建议失败: {e}")

    async def _find_similar_tags(self, tag: TagInfo) -> List[Tuple[TagInfo, float]]:
        """查找相似标签"""
        try:
            logger.info(f"[标签管理器] 查找相似标签: tag_id={tag.id}, tag_name={tag.tag_name}")
            conn = self.db_manager.get_connection()
            cursor = conn.cursor(dictionary=True)

            cursor.execute('SELECT * FROM tags WHERE id != %s', (tag.id,))
            all_tags = cursor.fetchall()

            cursor.close()
            conn.close()

            similar = []
            for other in all_tags:
                ratio = SequenceMatcher(
                    None,
                    tag.tag_name,
                    other['tag_name']
                ).ratio()

                if ratio > 0.7:
                    similar.append((TagInfo(**other), ratio))

            logger.info(f"[标签管理器] 找到{len(similar)}个相似标签")
            return sorted(similar, key=lambda x: x[1], reverse=True)[:5]

        except Exception as e:
            logger.error(f"[标签管理器] 查找相似标签失败: {e}")
            return []

    async def _create_merge_suggestion(
        self,
        source_tag: TagInfo,
        target_tag: TagInfo,
        score: float
    ):
        """创建合并建议"""
        try:
            conn = self.db_manager.get_connection()
            cursor = conn.cursor()

            reason = f"标签'{source_tag.display_name}'与'{target_tag.display_name}'相似度{score:.2f}"

            cursor.execute('''
                INSERT INTO tag_merge_suggestions
                (source_tag_id, target_tag_id, similarity_score, reason)
                VALUES (%s, %s, %s, %s)
            ''', (source_tag.id, target_tag.id, score, reason))

            conn.commit()
            cursor.close()
            conn.close()

            logger.info(f"[标签管理器] 创建标签合并建议: {reason}")

        except Exception as e:
            logger.error(f"[标签管理器] 创建合并建议失败: {e}")


class TagHandler:
    """标签处理器"""

    def __init__(
        self,
        db_manager,
        tag_manager: TagManager,
        markdown_writer: MarkdownWriter,
        ai_analyzer
    ):
        self.db_manager = db_manager
        self.tag_manager = tag_manager
        self.markdown_writer = markdown_writer
        self.ai_analyzer = ai_analyzer
        logger.info("[标签处理器] 初始化完成")

    async def handle(self, arguments: dict, context: dict):
        """处理标签任务"""
        try:
            tags = arguments.get('tags', [])
            content = arguments.get('content', '')
            has_image = arguments.get('has_image', False)

            logger.info(f"处理标签内容: tags={tags}, has_image={has_image}")

            # 1. 处理图片（如果有）
            image_descriptions = []
            image_paths = []

            if has_image:
                messages = context.get('messages', [])
                for msg in messages:
                    for comp in msg.message_obj.message:
                        if comp.__class__.__name__ == 'Image':
                            # 获取图片路径（从media_files表）
                            # TODO: 实际实现需要根据Image组件获取路径

                            # 调用AI描述图片
                            # img_desc = await self.ai_analyzer.describe_image(img_path)
                            # image_descriptions.append(img_desc)
                            pass

            # 2. 写入Markdown
            markdown_path = await self.markdown_writer.write_tagged_content(
                tags=tags,
                content=content,
                has_image=has_image,
                image_descriptions=image_descriptions,
                image_paths=image_paths
            )

            # 3. 保存到数据库
            content_id = await self._save_to_db(
                conversation_id=context.get('conversation_id'),
                creator_id=context.get('sender_id'),
                content=content,
                markdown_path=markdown_path,
                original_messages=context.get('messages', [])
            )

            # 4. 处理标签
            if content_id:
                await self.tag_manager.process_tags(
                    raw_tags=tags,
                    content_id=content_id,
                    tagged_by='ai'
                )

            logger.info(f"标签内容处理完成: content_id={content_id}")

        except Exception as e:
            logger.error(f"处理标签内容异常: {e}", exc_info=True)

    async def _save_to_db(
        self,
        conversation_id: str,
        creator_id: str,
        content: str,
        markdown_path: str,
        original_messages: list
    ) -> Optional[int]:
        """保存到数据库"""
        try:
            logger.info(f"[标签处理器] 保存标签内容: conversation_id={conversation_id}")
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
                INSERT INTO tagged_contents
                (content_type, conversation_id, creator_id, content, markdown_path, original_messages)
                VALUES (%s, %s, %s, %s, %s, %s)
            ''', ('text', conversation_id, creator_id, content, markdown_path, original_json))

            content_id = cursor.lastrowid

            conn.commit()
            cursor.close()
            conn.close()

            logger.info(f"[标签处理器] 内容保存成功，ID={content_id}")
            return content_id

        except Exception as e:
            logger.error(f"[标签处理器] 保存标签内容到数据库失败: {e}")
            return None
