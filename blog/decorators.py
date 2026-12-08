"""轻量级限流：基于 Django 缓存实现固定窗口计数，无需额外依赖。

生产环境配置 Redis 后，多进程/多实例共享同一份计数；
本地 LocMem 则按进程计数，足以防止误用与脚本刷接口。
"""

import time
from functools import wraps

from django.conf import settings
from django.core.cache import cache
from django.http import JsonResponse


def api_login_required(view_func):
    """AJAX 接口专用登录校验：返回 401 JSON，而不是 302 跳转登录页。"""

    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return JsonResponse({"error": "请先登录后再使用 AI 功能"}, status=401)
        return view_func(request, *args, **kwargs)

    return wrapper


def _client_ip(request) -> str:
    # 不信任 X-Forwarded-For，避免伪造请求头绕过限流
    return request.META.get("REMOTE_ADDR", "unknown")


def rate_limit(scope: str, limit: int | None = None, window: int = 3600):
    def decorator(view_func):
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            limit_value = settings.AI_RATE_LIMIT_PER_HOUR if limit is None else limit
            if limit_value <= 0:
                return view_func(request, *args, **kwargs)

            identity = (
                f"user:{request.user.pk}"
                if request.user.is_authenticated
                else f"ip:{_client_ip(request)}"
            )
            window_id = int(time.time() // window)
            cache_key = f"ratelimit:{scope}:{identity}:{window_id}"

            try:
                if cache.add(cache_key, 1, timeout=window):
                    count = 1
                else:
                    try:
                        count = cache.incr(cache_key)
                    except ValueError:
                        cache.set(cache_key, 1, timeout=window)
                        count = 1
            except Exception:  # 缓存不可用时放行，避免限流组件拖垮业务
                count = 0

            if count > limit_value:
                retry_after = window - int(time.time()) % window
                response = JsonResponse(
                    {"error": f"请求过于频繁，请 {retry_after} 秒后再试"},
                    status=429,
                )
                response["Retry-After"] = str(retry_after)
                return response

            return view_func(request, *args, **kwargs)

        return wrapper

    return decorator
