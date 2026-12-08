"""Celery 应用入口。

本地未配置 Redis 时通过 CELERY_TASK_ALWAYS_EAGER 同步执行，
生产环境在 docker-compose 中启动独立 worker 消费异步任务。
"""

import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "ai_blog.settings")

app = Celery("ai_blog")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
