"""
时间表达式解析器

解析自然语言时间表达式为datetime对象
"""

from datetime import datetime
from typing import Optional
from astrbot.api import logger

try:
    import dateparser
    DATEPARSER_AVAILABLE = True
except ImportError:
    DATEPARSER_AVAILABLE = False
    logger.warning("dateparser未安装，时间解析功能将不可用")


def parse_time_expression(
    expr: str,
    timezone: str = 'Asia/Shanghai',
    base_time: Optional[datetime] = None
) -> Optional[datetime]:
    """
    解析时间表达式

    支持的格式：
    - "明天8点" -> 2025-01-16 08:00:00
    - "2小时后" -> 2025-01-15 14:30:00
    - "下周一上午10点" -> 2025-01-20 10:00:00
    - "2025年1月20日下午3点" -> 2025-01-20 15:00:00

    Args:
        expr: 时间表达式
        timezone: 时区，默认Asia/Shanghai
        base_time: 基准时间，默认当前时间

    Returns:
        datetime对象，解析失败返回None
    """
    if not DATEPARSER_AVAILABLE:
        logger.error("dateparser未安装，无法解析时间")
        return None

    try:
        # 使用dateparser解析
        dt = dateparser.parse(
            expr,
            languages=['zh', 'en'],
            settings={
                'TIMEZONE': timezone,
                'RETURN_AS_TIMEZONE_AWARE': True,
                'PREFER_DATES_FROM': 'future',  # 优先解析为未来时间
                'RELATIVE_BASE': base_time or datetime.now()
            }
        )

        if dt is None:
            logger.warning(f"无法解析时间表达式: {expr}")
            return None

        # 确保时间在未来
        now = datetime.now(dt.tzinfo)
        if dt <= now:
            logger.warning(f"解析的时间已过期: {dt}, 表达式: {expr}")
            return None

        logger.info(f"时间解析成功: '{expr}' -> {dt}")
        return dt

    except Exception as e:
        logger.error(f"时间解析异常: {e}, 表达式: {expr}")
        return None


def format_time_delta(dt: datetime, base_time: Optional[datetime] = None) -> str:
    """
    格式化时间差为人类可读文本

    Args:
        dt: 目标时间
        base_time: 基准时间，默认当前时间

    Returns:
        格式化文本，如"2小时30分钟后"
    """
    if base_time is None:
        base_time = datetime.now(dt.tzinfo)

    delta = dt - base_time

    if delta.total_seconds() < 0:
        return "已过期"

    days = delta.days
    seconds = delta.seconds
    hours = seconds // 3600
    minutes = (seconds % 3600) // 60

    parts = []
    if days > 0:
        parts.append(f"{days}天")
    if hours > 0:
        parts.append(f"{hours}小时")
    if minutes > 0:
        parts.append(f"{minutes}分钟")

    if not parts:
        parts.append("不到1分钟")

    return "".join(parts) + "后"
