"""
Markdown写入器抽象基类和适配器实现

支持多种存储后端：本地文件、飞书、Obsidian等
"""

from abc import ABC, abstractmethod
from datetime import datetime
from typing import List, Optional, Dict
from astrbot.api import logger


class MarkdownWriterBase(ABC):
    """Markdown写入器抽象基类"""

    @abstractmethod
    async def write_reminder(
        self,
        remind_time: datetime,
        content: str,
        time_expression: str,
        tags: Optional[List[str]] = None
    ) -> str:
        """
        写入提醒Markdown

        Args:
            remind_time: 提醒时间
            content: 提醒内容
            time_expression: 时间表达式
            tags: 标签列表

        Returns:
            存储标识（文件路径、文档ID等）
        """
        pass

    @abstractmethod
    async def write_tagged_content(
        self,
        tags: List[str],
        content: str,
        has_image: bool,
        image_descriptions: Optional[List[str]] = None,
        image_paths: Optional[List[str]] = None
    ) -> str:
        """写入标签内容Markdown"""
        pass

    @abstractmethod
    async def write_link(
        self,
        url: str,
        link_type: str,
        title: str,
        description: str = "",
        tags: Optional[List[str]] = None
    ) -> str:
        """
        写入链接Markdown

        Args:
            url: 链接地址
            link_type: 链接类型
            title: 标题
            description: 描述
            tags: 标签列表（新增）

        Returns:
            存储标识
        """
        pass


class LocalFileWriter(MarkdownWriterBase):
    """本地文件系统Markdown写入器"""

    def __init__(self, base_path: str = './data/knowledge_base'):
        """
        初始化本地文件写入器

        Args:
            base_path: Markdown文件存储根目录
        """
        self.base_path = base_path
        import os
        os.makedirs(base_path, exist_ok=True)
        logger.info(f"本地文件Markdown写入器已初始化: {base_path}")

    async def write_reminder(
        self,
        remind_time: datetime,
        content: str,
        time_expression: str,
        tags: Optional[List[str]] = None
    ) -> str:
        """写入提醒Markdown到本地文件"""
        try:
            import os

            # 按年月组织
            save_dir = os.path.join(
                self.base_path,
                'reminders',
                str(remind_time.year),
                f'{remind_time.month:02d}'
            )
            os.makedirs(save_dir, exist_ok=True)

            # 文件名
            filename = f"{remind_time.strftime('%Y%m%d_%H%M%S')}_{content[:20]}.md"
            file_path = os.path.join(save_dir, filename)

            # 写入内容
            markdown_content = f"""# 提醒: {content}

## 时间信息

- **提醒时间**: {remind_time.strftime('%Y-%m-%d %H:%M:%S')}
- **时间表达式**: {time_expression}
- **创建时间**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}

## 提醒内容

{content}

"""

            # 添加标签
            if tags:
                markdown_content += f"\n## 标签\n\n{', '.join([f'`{tag}`' for tag in tags])}\n"

            markdown_content += "\n---\n\n*由智能消息收集插件自动生成*\n"

            with open(file_path, 'w', encoding='utf-8') as f:
                f.write(markdown_content)

            logger.info(f"提醒Markdown已写入本地: {file_path}")
            return file_path

        except Exception as e:
            logger.error(f"写入提醒Markdown失败: {e}")
            return ""

    async def write_tagged_content(
        self,
        tags: List[str],
        content: str,
        has_image: bool,
        image_descriptions: Optional[List[str]] = None,
        image_paths: Optional[List[str]] = None
    ) -> str:
        """写入标签内容Markdown到本地文件"""
        try:
            import os

            # 按第一个标签组织
            primary_tag = tags[0] if tags else 'uncategorized'
            save_dir = os.path.join(self.base_path, primary_tag)
            os.makedirs(save_dir, exist_ok=True)

            # 文件名
            now = datetime.now()
            filename = f"{now.strftime('%Y%m%d_%H%M%S')}_{content[:20]}.md"
            file_path = os.path.join(save_dir, filename)

            # 写入内容
            markdown_content = f"""# {content}

## 标签

{', '.join([f'`{tag}`' for tag in tags])}

## 内容

{content}

"""

            # 添加图片
            if has_image and image_paths:
                markdown_content += "\n## 图片\n\n"
                for i, (img_path, img_desc) in enumerate(
                    zip(image_paths, image_descriptions or [])
                , 1):
                    markdown_content += f"### 图片 {i}\n\n"
                    markdown_content += f"![图片{i}]({img_path})\n\n"
                    if img_desc:
                        markdown_content += f"**描述**: {img_desc}\n\n"

            markdown_content += f"""
---

**创建时间**: {now.strftime('%Y-%m-%d %H:%M:%S')}

*由智能消息收集插件自动生成*
"""

            with open(file_path, 'w', encoding='utf-8') as f:
                f.write(markdown_content)

            logger.info(f"标签内容Markdown已写入本地: {file_path}")
            return file_path

        except Exception as e:
            logger.error(f"写入标签内容Markdown失败: {e}")
            return ""

    async def write_link(
        self,
        url: str,
        link_type: str,
        title: str,
        description: str = "",
        tags: Optional[List[str]] = None
    ) -> str:
        """写入链接Markdown到本地文件"""
        try:
            import os

            # 如果有标签，按第一个标签组织；否则按日期组织
            now = datetime.now()

            if tags and len(tags) > 0:
                # 按标签组织
                primary_tag = tags[0]
                save_dir = os.path.join(self.base_path, primary_tag, 'links')
            else:
                # 按日期组织
                save_dir = os.path.join(
                    self.base_path,
                    'links',
                    str(now.year),
                    f'{now.month:02d}'
                )

            os.makedirs(save_dir, exist_ok=True)

            # 文件名
            filename = f"{now.strftime('%Y%m%d_%H%M%S')}_{link_type}_{title[:20]}.md"
            file_path = os.path.join(save_dir, filename)

            # 写入内容
            markdown_content = f"""# {title}

## 链接信息

- **URL**: {url}
- **类型**: {link_type}
- **保存时间**: {now.strftime('%Y-%m-%d %H:%M:%S')}

"""

            # 添加标签
            if tags:
                markdown_content += f"## 标签\n\n{', '.join([f'`{tag}`' for tag in tags])}\n\n"

            markdown_content += f"""## 描述

{description}

---

*由智能消息收集插件自动生成*
"""

            with open(file_path, 'w', encoding='utf-8') as f:
                f.write(markdown_content)

            logger.info(f"链接Markdown已写入本地: {file_path}")
            return file_path

        except Exception as e:
            logger.error(f"写入链接Markdown失败: {e}")
            return ""


class FeishuWriter(MarkdownWriterBase):
    """飞书文档Markdown写入器（占位实现）"""

    def __init__(self, app_id: str, app_secret: str, folder_token: str):
        """
        初始化飞书写入器

        Args:
            app_id: 飞书应用ID
            app_secret: 飞书应用密钥
            folder_token: 目标文件夹Token
        """
        self.app_id = app_id
        self.app_secret = app_secret
        self.folder_token = folder_token
        logger.info("飞书Markdown写入器已初始化")

    async def write_reminder(
        self,
        remind_time: datetime,
        content: str,
        time_expression: str,
        tags: Optional[List[str]] = None
    ) -> str:
        """写入提醒到飞书文档"""
        # TODO: 实现飞书API调用
        logger.warning("飞书写入器暂未实现")
        return "feishu://reminder/xxx"

    async def write_tagged_content(
        self,
        tags: List[str],
        content: str,
        has_image: bool,
        image_descriptions: Optional[List[str]] = None,
        image_paths: Optional[List[str]] = None
    ) -> str:
        """写入标签内容到飞书文档"""
        # TODO: 实现飞书API调用
        logger.warning("飞书写入器暂未实现")
        return "feishu://content/xxx"

    async def write_link(
        self,
        url: str,
        link_type: str,
        title: str,
        description: str = "",
        tags: Optional[List[str]] = None
    ) -> str:
        """写入链接到飞书文档"""
        # TODO: 实现飞书API调用
        logger.warning("飞书写入器暂未实现")
        return "feishu://link/xxx"


class ObsidianWriter(MarkdownWriterBase):
    """Obsidian Vault Markdown写入器（占位实现）"""

    def __init__(self, vault_path: str):
        """
        初始化Obsidian写入器

        Args:
            vault_path: Obsidian Vault路径
        """
        self.vault_path = vault_path
        logger.info(f"Obsidian Markdown写入器已初始化: {vault_path}")

    async def write_reminder(
        self,
        remind_time: datetime,
        content: str,
        time_expression: str,
        tags: Optional[List[str]] = None
    ) -> str:
        """写入提醒到Obsidian"""
        # TODO: 实现Obsidian格式化（支持双链、标签等）
        logger.warning("Obsidian写入器暂未实现")
        return f"{self.vault_path}/Reminders/xxx.md"

    async def write_tagged_content(
        self,
        tags: List[str],
        content: str,
        has_image: bool,
        image_descriptions: Optional[List[str]] = None,
        image_paths: Optional[List[str]] = None
    ) -> str:
        """写入标签内容到Obsidian"""
        # TODO: 实现Obsidian格式化
        logger.warning("Obsidian写入器暂未实现")
        return f"{self.vault_path}/Notes/xxx.md"

    async def write_link(
        self,
        url: str,
        link_type: str,
        title: str,
        description: str = "",
        tags: Optional[List[str]] = None
    ) -> str:
        """写入链接到Obsidian"""
        # TODO: 实现Obsidian格式化
        logger.warning("Obsidian写入器暂未实现")
        return f"{self.vault_path}/Links/xxx.md"


class MarkdownWriterFactory:
    """Markdown写入器工厂"""

    @staticmethod
    def create_writer(writer_type: str, config: dict) -> MarkdownWriterBase:
        """
        创建Markdown写入器

        Args:
            writer_type: 写入器类型 (local/feishu/obsidian)
            config: 配置字典

        Returns:
            Markdown写入器实例
        """
        if writer_type == 'local':
            base_path = config.get('base_path', './data/knowledge_base')
            return LocalFileWriter(base_path)

        elif writer_type == 'feishu':
            app_id = config.get('app_id', '')
            app_secret = config.get('app_secret', '')
            folder_token = config.get('folder_token', '')
            return FeishuWriter(app_id, app_secret, folder_token)

        elif writer_type == 'obsidian':
            vault_path = config.get('vault_path', '')
            return ObsidianWriter(vault_path)

        else:
            logger.warning(f"未知的写入器类型: {writer_type}，使用本地文件写入器")
            return LocalFileWriter()


# 为了向后兼容，保留旧的类名
MarkdownWriter = LocalFileWriter
