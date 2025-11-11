"""
链接处理器基类和GenericLinkHandler实现
"""

import json
from abc import ABC, abstractmethod
from typing import Optional, Dict
import re
import mysql.connector
from astrbot.api import logger

try:
    import requests
    from bs4 import BeautifulSoup
    REQUESTS_AVAILABLE = True
except ImportError:
    REQUESTS_AVAILABLE = False
    logger.warning("requests或beautifulsoup4未安装，链接处理功能将受限")

from ...storage.markdown_writer import MarkdownWriter


class LinkHandler(ABC):
    """链接处理器基类"""

    @abstractmethod
    async def can_handle(self, url: str) -> bool:
        """判断是否能处理该链接"""
        pass

    @abstractmethod
    async def extract_content(self, url: str) -> Dict:
        """
        提取链接内容

        Returns:
            {
                'title': 标题,
                'description': 描述,
                'content': 详细内容
            }
        """
        pass


class GenericLinkHandler(LinkHandler):
    """通用链接处理器 - 处理所有类型的链接"""

    def __init__(self, db_manager, markdown_writer: MarkdownWriter):
        self.db_manager = db_manager
        self.markdown_writer = markdown_writer
        logger.info("[通用链接处理器] 初始化完成")

    async def can_handle(self, url: str) -> bool:
        """通用处理器可以处理所有链接"""
        return True

    async def extract_content(self, url: str) -> Dict:
        """提取网页内容"""
        if not REQUESTS_AVAILABLE:
            logger.error("requests库未安装，无法提取网页内容")
            return {
                'title': url,
                'description': '无法提取内容（缺少依赖）',
                'content': ''
            }

        try:
            # 发送HTTP请求
            headers = {
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
            }
            response = requests.get(url, headers=headers, timeout=10)
            response.raise_for_status()

            # 解析HTML
            soup = BeautifulSoup(response.content, 'html.parser')

            # 提取标题
            title = soup.find('title')
            title = title.get_text().strip() if title else url

            # 提取描述
            description = ''
            meta_desc = soup.find('meta', attrs={'name': 'description'})
            if meta_desc and meta_desc.get('content'):
                description = meta_desc['content'].strip()

            # 提取主要内容（简单实现）
            content_parts = []
            for p in soup.find_all('p'):
                text = p.get_text().strip()
                if len(text) > 20:  # 过滤太短的段落
                    content_parts.append(text)

            content = '\n\n'.join(content_parts[:10])  # 最多10段

            logger.info(f"提取网页内容成功: {title}")

            return {
                'title': title,
                'description': description,
                'content': content
            }

        except Exception as e:
            logger.error(f"提取网页内容失败: {e}")
            return {
                'title': url,
                'description': f'提取失败: {str(e)}',
                'content': ''
            }


class BilibiliHandler(LinkHandler):
    """B站视频处理器（占位实现）"""

    async def can_handle(self, url: str) -> bool:
        return 'bilibili.com' in url

    async def extract_content(self, url: str) -> Dict:
        # TODO: 实现B站视频信息提取
        return {
            'title': 'B站视频',
            'description': '暂未实现B站视频解析',
            'content': url
        }


class DouyinHandler(LinkHandler):
    """抖音链接处理器（占位实现）"""

    async def can_handle(self, url: str) -> bool:
        return 'douyin.com' in url or 'iesdouyin.com' in url

    async def extract_content(self, url: str) -> Dict:
        # TODO: 实现抖音视频信息提取
        return {
            'title': '抖音视频',
            'description': '暂未实现抖音视频解析',
            'content': url
        }


class LinkProcessor:
    """链接处理器管理器"""

    def __init__(
        self,
        db_manager,
        markdown_writer: MarkdownWriter,
        ai_analyzer=None,
        tag_manager=None
    ):
        self.db_manager = db_manager
        self.markdown_writer = markdown_writer
        self.ai_analyzer = ai_analyzer
        self.tag_manager = tag_manager

        # 注册处理器（顺序很重要，越具体的越靠前）
        self.handlers = [
            BilibiliHandler(),
            DouyinHandler(),
            GenericLinkHandler(db_manager, markdown_writer),  # 通用处理器放最后
        ]

        logger.info(f"[链接处理器管理器] 已初始化，注册了{len(self.handlers)}个处理器")

    async def handle(self, arguments: dict, context: dict):
        """处理链接任务"""
        try:
            url = arguments.get('url')
            link_type = arguments.get('link_type', 'generic')

            if not url:
                logger.error("链接URL为空")
                return

            logger.info(f"处理链接: {url}, 类型: {link_type}")

            # 1. 选择处理器
            handler = await self._select_handler(url)

            if not handler:
                logger.error(f"未找到合适的链接处理器: {url}")
                return

            # 2. 提取内容
            extracted = await handler.extract_content(url)

            title = extracted.get('title', url)
            description = extracted.get('description', '')
            content = extracted.get('content', '')

            # 3. 使用AI分析链接内容并生成标签
            tags = []
            if self.ai_analyzer and self.tag_manager:
                tags = await self._analyze_link_tags(title, description, content, url)
                logger.info(f"AI为链接生成标签: {tags}")

            # 4. 写入Markdown（带标签）
            markdown_path = await self.markdown_writer.write_link(
                url=url,
                link_type=link_type,
                title=title,
                description=description + '\n\n' + content,
                tags=tags if tags else None
            )

            # 5. 保存到数据库
            content_id = await self._save_to_db(
                conversation_id=context.get('conversation_id'),
                creator_id=context.get('sender_id'),
                url=url,
                link_type=link_type,
                title=title,
                description=description,
                markdown_path=markdown_path,
                original_messages=context.get('messages', [])
            )

            # 6. 处理标签（规范化并关联到内容）
            if tags and self.tag_manager and content_id:
                await self.tag_manager.process_tags(
                    raw_tags=tags,
                    content_id=content_id,
                    tagged_by='ai'
                )
                logger.info(f"链接标签已处理: {tags}")

            logger.info(f"链接处理完成: {title}")

        except Exception as e:
            logger.error(f"处理链接异常: {e}", exc_info=True)

    async def _analyze_link_tags(self, title: str, description: str, content: str, url: str) -> list:
        """使用AI分析链接内容并生成标签"""
        try:
            # 构建分析提示词
            analysis_text = f"""请为以下链接内容分析并分配合适的标签：

标题：{title}
描述：{description}
内容摘要：{content[:500]}
链接：{url}

请根据内容主题，从以下预设标签中选择1-3个最合适的标签：
- 灵感/inspiration: 创意、想法、概念相关
- 工具/tool: 软件、应用、工具相关
- 学习/learning: 教程、文档、知识相关
- 工作/work: 工作任务、项目相关
- 生活/life: 生活日常、兴趣爱好相关

或者可以创建新的自定义标签。请只返回标签名称，用逗号分隔。"""

            # 调用AI分析（直接调用模型，不使用function calling）
            from dashscope import Generation

            response = Generation.call(
                api_key=self.ai_analyzer.api_key,
                model=self.ai_analyzer.model,
                messages=[
                    {'role': 'system', 'content': '你是一个标签分析助手，根据内容返回合适的标签。'},
                    {'role': 'user', 'content': analysis_text}
                ]
            )

            if response.status_code == 200:
                tags_text = response.output.text.strip()
                # 解析标签（可能是 "工具, 学习" 或 "tool, learning" 格式）
                tags = [tag.strip() for tag in tags_text.split(',') if tag.strip()]
                return tags[:3]  # 最多3个标签
            else:
                logger.warning(f"AI标签分析失败: {response.message}")
                return []

        except Exception as e:
            logger.error(f"AI分析链接标签异常: {e}")
            return []

    async def _select_handler(self, url: str) -> Optional[LinkHandler]:
        """选择合适的处理器"""
        for handler in self.handlers:
            if await handler.can_handle(url):
                return handler
        return None

    async def _save_to_db(
        self,
        conversation_id: str,
        creator_id: str,
        url: str,
        link_type: str,
        title: str,
        description: str,
        markdown_path: str,
        original_messages: list
    ) -> int:
        """保存到数据库（tagged_contents表），返回content_id"""
        try:
            logger.info(f"[链接处理器] 保存链接: url={url}, title={title}")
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
                (content_type, conversation_id, creator_id, content, title, description,
                 url, link_type, markdown_path, original_messages)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ''', ('link', conversation_id, creator_id, description, title, description,
                  url, link_type, markdown_path, original_json))

            content_id = cursor.lastrowid

            conn.commit()
            cursor.close()
            conn.close()

            logger.info(f"[链接处理器] 链接已保存到tagged_contents表，ID={content_id}")
            return content_id

        except Exception as e:
            logger.error(f"[链接处理器] 保存链接到数据库失败: {e}")
            return 0
