"""
数据库扩展模块

扩展数据库表结构，添加新功能所需的表
"""

import mysql.connector
from astrbot.api import logger


async def init_extended_tables(db_config: dict):
    """
    初始化扩展表结构

    Args:
        db_config: 数据库配置
    """
    try:
        logger.info("[扩展表初始化] 开始连接数据库...")
        conn = mysql.connector.connect(**db_config)
        cursor = conn.cursor()

        logger.info("[扩展表初始化] 开始初始化扩展数据库表...")

        # 1. 提醒表
        logger.info("[扩展表初始化] 创建提醒表...")
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS reminders (
                id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
                job_id VARCHAR(100) UNIQUE NOT NULL COMMENT 'APScheduler任务ID',
                conversation_id BIGINT UNSIGNED NOT NULL COMMENT '会话ID',
                creator_id BIGINT UNSIGNED NOT NULL COMMENT '创建者ID',
                target_user_id BIGINT UNSIGNED COMMENT '提醒对象ID',
                remind_time DATETIME NOT NULL COMMENT '提醒时间',
                content TEXT NOT NULL COMMENT '提醒内容',
                status ENUM('pending', 'sent', 'cancelled', 'failed') DEFAULT 'pending',
                original_message JSON COMMENT '原始消息内容',
                markdown_path VARCHAR(500) COMMENT 'Markdown文件路径',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,

                INDEX idx_remind_time (remind_time),
                INDEX idx_status (status),
                INDEX idx_creator (creator_id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
        ''')
        logger.info("[扩展表初始化] ✅ 提醒表创建完成")

        # 2. 标签主表
        logger.info("[扩展表初始化] 创建标签主表...")
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS tags (
                id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
                tag_name VARCHAR(50) NOT NULL UNIQUE COMMENT '标签名称(规范化后)',
                display_name VARCHAR(50) NOT NULL COMMENT '显示名称',
                tag_type ENUM('system', 'user', 'ai') DEFAULT 'ai' COMMENT '标签来源',
                parent_id BIGINT UNSIGNED COMMENT '父标签ID',
                level TINYINT DEFAULT 0 COMMENT '层级(0=根,1=子,2=孙)',
                usage_count INT UNSIGNED DEFAULT 0 COMMENT '使用次数',
                last_used_at TIMESTAMP NULL COMMENT '最后使用时间',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,

                INDEX idx_parent (parent_id),
                INDEX idx_usage (usage_count DESC),
                INDEX idx_type (tag_type),
                INDEX idx_last_used (last_used_at),
                FULLTEXT INDEX ft_name (tag_name, display_name) WITH PARSER ngram
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
        ''')
        logger.info("[扩展表初始化] ✅ 标签主表创建完成")

        # 3. 标签别名表
        logger.info("[扩展表初始化] 创建标签别名表...")
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS tag_aliases (
                id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
                tag_id BIGINT UNSIGNED NOT NULL COMMENT '标准标签ID',
                alias_name VARCHAR(50) NOT NULL COMMENT '别名',

                UNIQUE KEY uk_alias (alias_name),
                FOREIGN KEY (tag_id) REFERENCES tags(id) ON DELETE CASCADE,
                INDEX idx_tag (tag_id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
        ''')
        logger.info("[扩展表初始化] ✅ 标签别名表创建完成")

        # 4. 知识库内容表（统一存储文本和链接）
        logger.info("[扩展表初始化] 创建知识库内容表...")
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS tagged_contents (
                id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
                content_type ENUM('text', 'link') NOT NULL DEFAULT 'text' COMMENT '内容类型',
                conversation_id BIGINT UNSIGNED NOT NULL COMMENT '会话ID',
                creator_id BIGINT UNSIGNED NOT NULL COMMENT '创建者ID',
                content TEXT NOT NULL COMMENT '文本内容',
                title VARCHAR(500) COMMENT '标题',
                description TEXT COMMENT '描述',
                markdown_path VARCHAR(500) NOT NULL COMMENT 'Markdown文件路径',
                original_messages JSON COMMENT '原始消息数组',

                -- 链接专用字段
                url VARCHAR(2000) COMMENT '链接URL（content_type=link时使用）',
                link_type VARCHAR(50) COMMENT '链接类型（content_type=link时使用）',

                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

                INDEX idx_conversation (conversation_id),
                INDEX idx_creator (creator_id),
                INDEX idx_content_type (content_type),
                INDEX idx_created_at (created_at DESC),
                INDEX idx_url (url(100)),
                FULLTEXT INDEX ft_content (content) WITH PARSER ngram,
                FULLTEXT INDEX ft_title_desc (title, description) WITH PARSER ngram
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
        ''')
        logger.info("[扩展表初始化] ✅ 标签内容表创建完成")

        # 5. 内容标签关联表
        logger.info("[扩展表初始化] 创建内容标签关联表...")
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS content_tags (
                id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
                content_id BIGINT UNSIGNED NOT NULL COMMENT '内容ID',
                tag_id BIGINT UNSIGNED NOT NULL COMMENT '标签ID',
                confidence FLOAT DEFAULT 1.0 COMMENT 'AI置信度(0-1)',
                tagged_by ENUM('ai', 'user') DEFAULT 'ai',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

                UNIQUE KEY uk_content_tag (content_id, tag_id),
                FOREIGN KEY (content_id) REFERENCES tagged_contents(id) ON DELETE CASCADE,
                FOREIGN KEY (tag_id) REFERENCES tags(id) ON DELETE CASCADE,
                INDEX idx_content (content_id),
                INDEX idx_tag (tag_id),
                INDEX idx_confidence (confidence)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
        ''')
        logger.info("[扩展表初始化] ✅ 内容标签关联表创建完成")

        # 6. 标签合并建议表
        logger.info("[扩展表初始化] 创建标签合并建议表...")
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS tag_merge_suggestions (
                id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
                source_tag_id BIGINT UNSIGNED NOT NULL COMMENT '源标签',
                target_tag_id BIGINT UNSIGNED NOT NULL COMMENT '目标标签',
                similarity_score FLOAT COMMENT '相似度',
                reason TEXT COMMENT '建议原因',
                status ENUM('pending', 'approved', 'rejected') DEFAULT 'pending',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                handled_at TIMESTAMP NULL,

                FOREIGN KEY (source_tag_id) REFERENCES tags(id) ON DELETE CASCADE,
                FOREIGN KEY (target_tag_id) REFERENCES tags(id) ON DELETE CASCADE,
                INDEX idx_status (status),
                INDEX idx_created (created_at DESC),
                INDEX idx_similarity (similarity_score DESC)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
        ''')
        logger.info("[扩展表初始化] ✅ 标签合并建议表创建完成")

        # 7. 智能功能白名单表（支持多账号）
        logger.info("[扩展表初始化] 创建智能功能白名单表...")
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS smart_whitelist (
                id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
                receiver_id VARCHAR(100) NOT NULL COMMENT '接收者微信ID（机器人账号）',
                session_id VARCHAR(100) NOT NULL COMMENT '会话ID（群/私聊）',
                session_name VARCHAR(200) COMMENT '会话备注名',
                added_by VARCHAR(100) COMMENT '添加者',
                added_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE KEY uk_receiver_session (receiver_id, session_id),
                INDEX idx_receiver (receiver_id),
                INDEX idx_session (session_id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
        ''')
        logger.info("[扩展表初始化] ✅ 智能功能白名单表创建完成")

        conn.commit()

        # 初始化预设标签数据
        await _init_system_tags(cursor, conn)

        cursor.close()
        conn.close()

        logger.info("[扩展表初始化] ✅ 所有扩展表初始化完成")

    except Exception as e:
        logger.error(f"[扩展表初始化] ❌ 初始化扩展表失败: {e}", exc_info=True)


async def _init_system_tags(cursor, conn):
    """初始化系统预设标签"""
    try:
        # 检查是否已有数据
        logger.info("[系统标签初始化] 检查系统标签是否已存在...")
        cursor.execute("SELECT COUNT(*) FROM tags WHERE tag_type='system'")
        count = cursor.fetchone()[0]

        if count > 0:
            logger.info("[系统标签初始化] 系统标签已存在，跳过初始化")
            return

        logger.info("[系统标签初始化] 开始初始化系统预设标签...")

        # 一级标签
        logger.info("[系统标签初始化] 创建一级标签...")
        tags_level_0 = [
            ('inspiration', '💡 灵感', 'system', 0),
            ('tool', '🔧 工具', 'system', 0),
            ('learning', '📚 学习', 'system', 0),
            ('work', '💼 工作', 'system', 0),
            ('life', '🏠 生活', 'system', 0),
        ]

        for tag_name, display_name, tag_type, level in tags_level_0:
            cursor.execute('''
                INSERT INTO tags (tag_name, display_name, tag_type, level)
                VALUES (%s, %s, %s, %s)
            ''', (tag_name, display_name, tag_type, level))

        conn.commit()
        logger.info("[系统标签初始化] 一级标签创建完成")

        # 二级标签 - 工具类
        logger.info("[系统标签初始化] 创建工具类二级标签...")
        cursor.execute("SELECT id FROM tags WHERE tag_name='tool'")
        tool_parent_id = cursor.fetchone()[0]

        tags_tool = [
            ('software', '软件', 'system', 1, tool_parent_id),
            ('extension', '浏览器插件', 'system', 1, tool_parent_id),
            ('cli', '命令行工具', 'system', 1, tool_parent_id),
        ]

        for tag_name, display_name, tag_type, level, parent_id in tags_tool:
            cursor.execute('''
                INSERT INTO tags (tag_name, display_name, tag_type, level, parent_id)
                VALUES (%s, %s, %s, %s, %s)
            ''', (tag_name, display_name, tag_type, level, parent_id))

        # 二级标签 - 学习类
        logger.info("[系统标签初始化] 创建学习类二级标签...")
        cursor.execute("SELECT id FROM tags WHERE tag_name='learning'")
        learning_parent_id = cursor.fetchone()[0]

        tags_learning = [
            ('programming', '编程', 'system', 1, learning_parent_id),
            ('design', '设计', 'system', 1, learning_parent_id),
            ('language', '语言学习', 'system', 1, learning_parent_id),
        ]

        for tag_name, display_name, tag_type, level, parent_id in tags_learning:
            cursor.execute('''
                INSERT INTO tags (tag_name, display_name, tag_type, level, parent_id)
                VALUES (%s, %s, %s, %s, %s)
            ''', (tag_name, display_name, tag_type, level, parent_id))

        conn.commit()
        logger.info("[系统标签初始化] 二级标签创建完成")

        # 预设别名
        logger.info("[系统标签初始化] 创建标签别名...")
        aliases = [
            ('inspiration', ['创意', '想法', '点子']),
            ('tool', ['工具推荐', '软件推荐', '好用工具']),
            ('learning', ['学习笔记', '知识', '教程']),
        ]

        for tag_name, alias_list in aliases:
            cursor.execute("SELECT id FROM tags WHERE tag_name=%s", (tag_name,))
            tag_id = cursor.fetchone()[0]

            for alias in alias_list:
                cursor.execute('''
                    INSERT INTO tag_aliases (tag_id, alias_name)
                    VALUES (%s, %s)
                ''', (tag_id, alias))

        conn.commit()
        logger.info("[系统标签初始化] ✅ 系统预设标签初始化完成")

    except Exception as e:
        logger.error(f"[系统标签初始化] ❌ 初始化系统标签失败: {e}")
