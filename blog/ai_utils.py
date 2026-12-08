"""兼容旧调用路径。

AI 实现已拆分到 ``blog.services``，这里只做转发，避免旧代码 import 失败。
新代码请直接从 ``blog.services`` 导入。
"""

from .services.ai_service import (
    analyze_sentiment,
    generate_summary,
    generate_title,
    polish_content,
)
from .services.recommender import recommend_blogs

__all__ = [
    "analyze_sentiment",
    "generate_summary",
    "generate_title",
    "polish_content",
    "recommend_blogs",
]
