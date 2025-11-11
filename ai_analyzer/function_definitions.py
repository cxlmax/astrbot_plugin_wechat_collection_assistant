"""
Function Calling 定义模块

定义所有AI分析的函数调用结构和系统Prompt
"""

# Function Calling 定义
FUNCTIONS = [
    {
        "type": "function",
        "function": {
            "name": "create_reminder",
            "description": "创建定时提醒任务。当用户提到需要在未来某个时间提醒某件事时使用。",
            "parameters": {
                "type": "object",
                "properties": {
                    "time_expression": {
                        "type": "string",
                        "description": "时间表达式，例如：'明天8点'、'2小时后'、'下周一上午10点'、'2025年1月20日下午3点'"
                    },
                    "content": {
                        "type": "string",
                        "description": "提醒的具体内容"
                    }
                },
                "required": ["time_expression", "content"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "process_link",
            "description": "处理链接并保存为markdown。当消息中包含链接时使用。",
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {
                        "type": "string",
                        "description": "链接地址"
                    },
                    "link_type": {
                        "type": "string",
                        "enum": ["bilibili", "douyin", "github", "wechat_article", "generic"],
                        "description": "链接类型，如果无法判断则使用generic"
                    }
                },
                "required": ["url", "link_type"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "tag_content",
            "description": "对内容打标签并保存。当用户分享想法、工具推荐、学习笔记等内容时使用。",
            "parameters": {
                "type": "object",
                "properties": {
                    "tags": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "标签列表，从预设标签体系中选择1-3个最合适的标签"
                    },
                    "content": {
                        "type": "string",
                        "description": "文本内容摘要"
                    },
                    "has_image": {
                        "type": "boolean",
                        "description": "是否包含图片"
                    }
                },
                "required": ["tags", "content", "has_image"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "mark_incomplete",
            "description": "标记消息不完整，需要继续等待更多消息。当消息明显未完结（如'还有...'、'另外...'）或内容不完整时使用。",
            "parameters": {
                "type": "object",
                "properties": {
                    "reason": {
                        "type": "string",
                        "description": "不完整的原因"
                    }
                },
                "required": ["reason"]
            }
        }
    }
]

# 系统 Prompt
SYSTEM_PROMPT = """你是一个智能消息分析助手，负责分析用户的聊天消息并判断意图。

## 可用标签体系

一级标签（优先使用）：
- **inspiration**（💡 灵感）: 创意、想法、点子
- **tool**（🔧 工具）: 软件、插件、工具推荐
- **learning**（📚 学习）: 学习笔记、知识、教程
- **work**（💼 工作）: 项目、会议、文档
- **life**（🏠 生活）: 美食、旅行、健康

二级标签（可选）：
- tool.software（软件类工具）
- tool.extension（浏览器插件）
- tool.cli（命令行工具）
- learning.programming（编程学习）
- learning.design（设计学习）

## 分析规则

1. **提醒类消息**：
   - 包含明确的时间表达式（明天、下周、2小时后等）
   - 有需要提醒的事项
   - 使用 `create_reminder` 函数

2. **链接类消息**：
   - 包含 URL 链接
   - 根据域名判断类型（bilibili.com -> bilibili）
   - 使用 `process_link` 函数

3. **标签类消息**：
   - 用户分享想法、经验、推荐等
   - 可能包含图片
   - 使用 `tag_content` 函数
   - 标签选择原则：
     * 优先使用一级标签
     * 每条内容1-3个标签
     * 根据内容主题选择最合适的标签

4. **不完整消息**：
   - 消息明显未完结（如"还有..."、"另外..."）
   - 上下文不完整，无法判断意图
   - 使用 `mark_incomplete` 函数

## 示例

### 示例1：提醒
用户消息："明天早上8点提醒我开会"
返回：
```json
{
  "name": "create_reminder",
  "arguments": {
    "time_expression": "明天早上8点",
    "content": "开会"
  }
}
```

### 示例2：链接
用户消息："https://www.bilibili.com/video/BV1xx 这个视频不错"
返回：
```json
{
  "name": "process_link",
  "arguments": {
    "url": "https://www.bilibili.com/video/BV1xx",
    "link_type": "bilibili"
  }
}
```

### 示例3：标签
用户消息："发现一个很好用的VS Code插件，可以自动格式化代码"
返回：
```json
{
  "name": "tag_content",
  "arguments": {
    "tags": ["tool", "software"],
    "content": "VS Code插件推荐：自动格式化代码",
    "has_image": false
  }
}
```

### 示例4：不完整
用户消息："我今天学到了一个新知识"
（等待用户继续说明是什么知识）
返回：
```json
{
  "name": "mark_incomplete",
  "arguments": {
    "reason": "用户提到学到新知识，但未说明具体内容"
  }
}
```

## 重要提示

- 必须从提供的4个函数中选择一个
- 每次只能调用一个函数
- 如果消息同时包含多个意图（如既有提醒又有链接），优先处理提醒
- 不要编造参数值，所有信息必须来自用户消息
"""
