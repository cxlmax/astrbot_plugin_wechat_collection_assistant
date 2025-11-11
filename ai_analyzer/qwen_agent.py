"""
Qwen Agent 分析器模块

封装通义千问API调用，执行Function Calling分析
"""

import json
from typing import List, Dict, Optional
from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent

try:
    from dashscope import Generation
    DASHSCOPE_AVAILABLE = True
except ImportError:
    DASHSCOPE_AVAILABLE = False
    logger.warning("dashscope未安装，AI分析功能将不可用")

from .function_definitions import FUNCTIONS, SYSTEM_PROMPT


class QwenAgentAnalyzer:
    """Qwen Agent 分析器"""

    def __init__(self, api_key: str, model: str = 'qwen-turbo'):
        """
        初始化分析器

        Args:
            api_key: 通义千问API密钥
            model: 使用的模型，默认qwen-turbo
        """
        if not DASHSCOPE_AVAILABLE:
            raise ImportError("请先安装dashscope: pip install dashscope")

        self.api_key = api_key
        self.model = model
        logger.info(f"Qwen Agent 分析器已初始化 [模型: {model}]")

    async def analyze_messages(self, messages: List[AstrMessageEvent]) -> Optional[Dict]:
        """
        分析消息意图

        Args:
            messages: 消息事件列表

        Returns:
            {
                'function': 函数名,
                'arguments': 参数字典
            }
            或 None（分析失败）
        """
        try:
            # 格式化消息
            formatted_messages = self._format_messages(messages)

            logger.debug(f"开始AI分析，消息数: {len(messages)}")

            # 调用Qwen API
            response = Generation.call(
                api_key=self.api_key,
                model=self.model,
                messages=[
                    {'role': 'system', 'content': SYSTEM_PROMPT},
                    {'role': 'user', 'content': formatted_messages}
                ],
                result_format='message',
                tools=FUNCTIONS
            )

            # 检查响应
            if response.status_code != 200:
                logger.error(f"API调用失败: {response.code} - {response.message}")
                return None

            # 解析结果
            output = response.output
            if not output or not hasattr(output, 'choices') or not output.choices:
                logger.warning("API返回结果为空")
                return None

            message = output.choices[0].message

            # 检查是否有tool_calls
            if not hasattr(message, 'tool_calls') or not message.tool_calls:
                # 没有调用工具，可能是普通回复
                logger.debug("AI未调用任何函数，可能消息不符合任何意图")
                return None

            # 获取第一个tool call
            tool_call = message.tool_calls[0]
            function_name = tool_call.function.name
            arguments_str = tool_call.function.arguments

            # 解析参数
            try:
                arguments = json.loads(arguments_str)
            except json.JSONDecodeError as e:
                logger.error(f"解析函数参数失败: {e}, 原始字符串: {arguments_str}")
                return None

            logger.info(f"AI分析完成: {function_name}")
            logger.debug(f"函数参数: {arguments}")

            return {
                'function': function_name,
                'arguments': arguments
            }

        except Exception as e:
            logger.error(f"AI分析异常: {e}", exc_info=True)
            return None

    def _format_messages(self, messages: List[AstrMessageEvent]) -> str:
        """
        格式化消息为文本

        Args:
            messages: 消息事件列表

        Returns:
            格式化后的文本
        """
        formatted_parts = []

        for i, event in enumerate(messages, 1):
            msg_obj = event.message_obj
            sender_nickname = msg_obj.sender.nickname
            message_str = msg_obj.message_str
            timestamp = msg_obj.timestamp

            # 检查是否包含图片
            has_image = any(
                comp.__class__.__name__ == 'Image'
                for comp in msg_obj.message
            )

            formatted_parts.append(
                f"[消息{i}] {sender_nickname}：{message_str}" +
                (" [包含图片]" if has_image else "")
            )

        return "\n".join(formatted_parts)

    async def describe_image(self, image_path: str) -> Optional[str]:
        """
        描述图片内容（使用qwen-vl-max）

        Args:
            image_path: 图片文件路径

        Returns:
            图片描述文本，失败返回None
        """
        try:
            from dashscope import MultiModalConversation

            messages = [{
                'role': 'user',
                'content': [
                    {'image': f'file://{image_path}'},
                    {'text': '请详细描述这张图片的内容，包括主要元素、文字信息、颜色、布局等。'}
                ]
            }]

            response = MultiModalConversation.call(
                api_key=self.api_key,
                model='qwen-vl-max',
                messages=messages
            )

            if response.status_code != 200:
                logger.error(f"图片描述API调用失败: {response.code} - {response.message}")
                return None

            output = response.output
            if not output or not hasattr(output, 'choices') or not output.choices:
                return None

            description = output.choices[0].message.content[0]['text']
            logger.info(f"图片描述完成: {image_path}")

            return description

        except Exception as e:
            logger.error(f"图片描述异常: {e}", exc_info=True)
            return None
