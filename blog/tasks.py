"""异步任务：评论情感分析。

评论提交后立即返回，情感分析在后台执行；本地未配置 Redis 时
Celery eager 模式会同步执行，行为一致，方便开发与测试。
"""

import logging

from celery import shared_task

from .models import Comment
from .services import analyze_sentiment

logger = logging.getLogger(__name__)


@shared_task(bind=True, ignore_result=True, max_retries=2, default_retry_delay=10)
def analyze_comment_sentiment(self, comment_id: int) -> None:
    try:
        comment = Comment.objects.get(pk=comment_id)
    except Comment.DoesNotExist:
        logger.warning("评论 %s 不存在，跳过情感分析", comment_id)
        return

    if comment.sentiment_analyzed:
        return

    try:
        score = analyze_sentiment(comment.content)
    except Exception as exc:  # 交给 Celery 重试，超过次数后保持待分析状态
        logger.warning("评论 %s 情感分析失败，准备重试：%s", comment_id, exc)
        raise self.retry(exc=exc) from exc

    Comment.objects.filter(pk=comment_id).update(
        sentiment=score, sentiment_analyzed=True
    )
