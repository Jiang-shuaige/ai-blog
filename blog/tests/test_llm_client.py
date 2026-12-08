from types import SimpleNamespace

from django.test import SimpleTestCase

from blog.services.llm_client import LLMClient, LLMUnavailable


class FakeCompletions:
    def __init__(self, error=None, content="ok"):
        self.error = error
        self.content = content
        self.calls = 0

    def create(self, **kwargs):
        self.calls += 1
        if self.error:
            raise self.error
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=self.content))],
            usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5),
        )


def make_client(error=None, content="ok"):
    completions = FakeCompletions(error=error, content=content)
    sdk = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    return LLMClient(sdk_client=sdk, force_enabled=True), completions


class LLMClientTests(SimpleTestCase):
    def test_disabled_without_api_key(self):
        client = LLMClient(force_enabled=False)
        with self.assertRaises(LLMUnavailable):
            client.complete([{"role": "user", "content": "hi"}])

    def test_successful_call(self):
        client, completions = make_client(content="正文")
        result = client.complete([{"role": "user", "content": "hi"}])
        self.assertEqual(result, "正文")
        self.assertEqual(completions.calls, 1)

    def test_empty_response_raises(self):
        client, _ = make_client(content="   ")
        with self.assertRaises(LLMUnavailable):
            client.complete([{"role": "user", "content": "hi"}])

    def test_failure_opens_circuit_breaker(self):
        client, completions = make_client(error=RuntimeError("timeout"))
        for _ in range(3):
            with self.assertRaises(LLMUnavailable):
                client.complete([{"role": "user", "content": "hi"}])

        # 熔断后不再真正发起请求
        with self.assertRaises(LLMUnavailable):
            client.complete([{"role": "user", "content": "hi"}])
        self.assertEqual(completions.calls, 3)

    def test_success_resets_breaker(self):
        completions = FakeCompletions(error=RuntimeError("timeout"))
        client = LLMClient(
            sdk_client=SimpleNamespace(chat=SimpleNamespace(completions=completions)),
            force_enabled=True,
        )

        for _ in range(2):
            with self.assertRaises(LLMUnavailable):
                client.complete([{"role": "user", "content": "hi"}])

        completions.error = None
        completions.content = "恢复"
        self.assertEqual(client.complete([{"role": "user", "content": "hi"}]), "恢复")
        self.assertTrue(client.breaker.allow_request())

        # 成功调用后失败计数清零，再失败两次仍不会熔断
        completions.error = RuntimeError("又失败了")
        for _ in range(2):
            with self.assertRaises(LLMUnavailable):
                client.complete([{"role": "user", "content": "hi"}])
        self.assertTrue(client.breaker.allow_request())

    def test_reset_breaker(self):
        client, _ = make_client(error=RuntimeError("timeout"))
        for _ in range(3):
            with self.assertRaises(LLMUnavailable):
                client.complete([{"role": "user", "content": "hi"}])
        client.reset_breaker()
        self.assertTrue(client.breaker.allow_request())
