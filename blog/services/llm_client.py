"""DeepSeek（OpenAI 兼容协议）客户端封装。

职责：
1. 统一超时、重试、异常转换；
2. 进程内熔断：连续失败后短时间内直接走本地降级，避免请求堆积；
3. 结构化日志：记录耗时、模型与 token 用量，便于排查与成本核算。
"""

import logging
import threading
import time
from dataclasses import dataclass

from django.conf import settings

logger = logging.getLogger(__name__)


class LLMUnavailable(Exception):
    """模型服务不可用（未配置、超时、限流、熔断等），调用方应走降级逻辑。"""


@dataclass
class CircuitBreaker:
    failure_threshold: int = 3
    cooldown_seconds: int = 60

    def __post_init__(self):
        self._failures = 0
        self._opened_at = 0.0
        self._lock = threading.Lock()

    def allow_request(self) -> bool:
        with self._lock:
            if self._opened_at == 0:
                return True
            if time.monotonic() - self._opened_at >= self.cooldown_seconds:
                # 冷却结束，进入半开状态，放行一次探测请求
                self._opened_at = 0.0
                self._failures = 0
                return True
            return False

    def record_success(self) -> None:
        with self._lock:
            self._failures = 0
            self._opened_at = 0.0

    def record_failure(self) -> None:
        with self._lock:
            self._failures += 1
            if self._failures >= self.failure_threshold:
                self._opened_at = time.monotonic()
                logger.warning("LLM 熔断器开启，%ss 内直接使用本地降级", self.cooldown_seconds)

    def reset(self) -> None:
        with self._lock:
            self._failures = 0
            self._opened_at = 0.0


class LLMClient:
    def __init__(self, sdk_client=None, force_enabled: bool | None = None):
        self._sdk_client = sdk_client
        self._force_enabled = force_enabled
        self._client_lock = threading.Lock()
        self._client_signature: tuple[str, str] | None = None
        self.breaker = CircuitBreaker()

    @property
    def enabled(self) -> bool:
        if self._force_enabled is not None:
            return self._force_enabled
        return bool(settings.DEEPSEEK_API_KEY)

    def _get_sdk_client(self):
        if self._sdk_client is not None:
            return self._sdk_client

        signature = (settings.DEEPSEEK_API_KEY, settings.DEEPSEEK_BASE_URL)
        with self._client_lock:
            if self._sdk_client is None or self._client_signature != signature:
                try:
                    from openai import OpenAI
                except ImportError as exc:  # pragma: no cover - 依赖缺失场景
                    raise LLMUnavailable("未安装 openai SDK") from exc

                self._sdk_client = OpenAI(
                    api_key=settings.DEEPSEEK_API_KEY,
                    base_url=settings.DEEPSEEK_BASE_URL,
                    timeout=settings.AI_TIMEOUT,
                    max_retries=settings.AI_MAX_RETRIES,
                )
                self._client_signature = signature
        return self._sdk_client

    def complete(
        self,
        messages: list[dict],
        temperature: float = 0.3,
        max_tokens: int | None = None,
    ) -> str:
        if not self.enabled:
            raise LLMUnavailable("未配置 DEEPSEEK_API_KEY")
        if not self.breaker.allow_request():
            raise LLMUnavailable("LLM 熔断中")

        started = time.monotonic()
        try:
            client = self._get_sdk_client()
            response = client.chat.completions.create(
                model=settings.DEEPSEEK_MODEL,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
            )
            content = (response.choices[0].message.content or "").strip()
            if not content:
                raise ValueError("模型返回空内容")
        except LLMUnavailable:
            raise
        except Exception as exc:
            self.breaker.record_failure()
            logger.warning(
                "LLM 调用失败（耗时 %.0fms）：%s",
                (time.monotonic() - started) * 1000,
                exc,
            )
            raise LLMUnavailable(str(exc)) from exc

        self.breaker.record_success()
        usage = getattr(response, "usage", None)
        logger.info(
            "LLM 调用成功 model=%s latency=%.0fms prompt_tokens=%s completion_tokens=%s",
            settings.DEEPSEEK_MODEL,
            (time.monotonic() - started) * 1000,
            getattr(usage, "prompt_tokens", "-"),
            getattr(usage, "completion_tokens", "-"),
        )
        return content

    def reset_breaker(self) -> None:
        self.breaker.reset()


_client = LLMClient()


def get_client() -> LLMClient:
    return _client
