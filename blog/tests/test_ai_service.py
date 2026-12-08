from unittest.mock import Mock, patch

from django.core.cache import cache
from django.test import SimpleTestCase, override_settings

from blog.services import ai_service
from blog.services.llm_client import LLMUnavailable

LONG_TEXT = "Django 是一个高效的 Python Web 框架，强调快速开发和整洁设计。" * 12


@override_settings(DEEPSEEK_API_KEY="", AI_CACHE_TTL=600)
class AIServiceFallbackTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def test_summary_falls_back_and_respects_max_length(self):
        summary = ai_service.generate_summary(LONG_TEXT, max_length=100)
        self.assertTrue(summary)
        self.assertLessEqual(len(summary), 100)

    def test_short_content_returns_prefix(self):
        text = "很短的一段文字"
        self.assertEqual(ai_service.generate_summary(text, max_length=100), text)

    def test_empty_content(self):
        self.assertEqual(ai_service.generate_summary(""), "")
        self.assertEqual(ai_service.generate_title(""), "无标题博客")
        self.assertEqual(ai_service.analyze_sentiment(""), 0.0)
        self.assertEqual(ai_service.polish_content(""), "")

    def test_title_fallback_uses_keywords(self):
        title = ai_service.generate_title(LONG_TEXT)
        self.assertTrue(title)
        self.assertLessEqual(len(title), 40)
        self.assertNotEqual(title, "我的博客")

    @patch("blog.services.ai_service._snownlp_sentiment", return_value=-0.6)
    def test_sentiment_falls_back_to_snownlp(self, mocked):
        self.assertEqual(ai_service.analyze_sentiment("这个功能太难用了"), -0.6)
        mocked.assert_called_once()

    def test_polish_falls_back_to_original(self):
        self.assertEqual(ai_service.polish_content(LONG_TEXT), LONG_TEXT)

    def test_extractive_summary_empty_text(self):
        self.assertEqual(ai_service.extractive_summary("", 100), "")

    def test_extractive_summary_not_longer_than_limit(self):
        result = ai_service.extractive_summary(LONG_TEXT, 60)
        self.assertLessEqual(len(result), 60)
        self.assertTrue(result)


@override_settings(DEEPSEEK_API_KEY="sk-test", AI_CACHE_TTL=600)
class AIServiceLLMTests(SimpleTestCase):
    def setUp(self):
        cache.clear()
        self.client_patcher = patch("blog.services.ai_service.get_client")
        self.get_client = self.client_patcher.start()
        self.addCleanup(self.client_patcher.stop)
        self.llm = Mock()
        self.get_client.return_value = self.llm

    def test_summary_uses_llm_and_caches_result(self):
        self.llm.complete.return_value = "这是一段精炼的摘要。"
        first = ai_service.generate_summary(LONG_TEXT)
        second = ai_service.generate_summary(LONG_TEXT)

        self.assertEqual(first, "这是一段精炼的摘要。")
        self.assertEqual(second, first)
        self.assertEqual(self.llm.complete.call_count, 1)

    def test_summary_cleans_code_fence_and_prefix(self):
        self.llm.complete.return_value = "```\n摘要：核心观点是快速开发。\n```"
        summary = ai_service.generate_summary(LONG_TEXT)
        self.assertEqual(summary, "核心观点是快速开发。")

    def test_summary_truncates_overlong_result(self):
        self.llm.complete.return_value = "这是第一句。这是第二句。这是第三句。"
        summary = ai_service.generate_summary(LONG_TEXT, max_length=6)
        self.assertLessEqual(len(summary), 6)

    def test_sentiment_parses_json(self):
        self.llm.complete.return_value = '{"score": 0.82}'
        self.assertEqual(ai_service.analyze_sentiment("体验非常棒"), 0.82)

    def test_sentiment_parses_plain_number_and_clamps(self):
        self.llm.complete.return_value = "5"
        self.assertEqual(ai_service.analyze_sentiment("太好了"), 1.0)
        cache.clear()
        self.llm.complete.return_value = "-9"
        self.assertEqual(ai_service.analyze_sentiment("太差了"), -1.0)

    @patch("blog.services.ai_service._snownlp_sentiment", return_value=0.2)
    def test_sentiment_unparsable_falls_back(self, mocked):
        self.llm.complete.return_value = "无法判断"
        self.assertEqual(ai_service.analyze_sentiment("嗯"), 0.2)
        mocked.assert_called_once()

    def test_title_strips_quotes(self):
        self.llm.complete.return_value = "“Django 实战指南”"
        self.assertEqual(ai_service.generate_title(LONG_TEXT), "Django 实战指南")

    def test_polish_rejects_abnormal_output(self):
        self.llm.complete.return_value = "短"
        self.assertEqual(ai_service.polish_content(LONG_TEXT), LONG_TEXT)

    def test_polish_accepts_reasonable_output(self):
        polished = LONG_TEXT.replace("高效", "高性能")
        self.llm.complete.return_value = polished
        self.assertEqual(ai_service.polish_content(LONG_TEXT), polished)

    @patch("blog.services.ai_service._snownlp_sentiment", return_value=0.0)
    def test_llm_failure_falls_back(self, mocked):
        self.llm.complete.side_effect = LLMUnavailable("超时")
        summary = ai_service.generate_summary(LONG_TEXT)
        self.assertTrue(summary)
        self.assertNotEqual(summary, "")

    def test_parse_sentiment_helper(self):
        self.assertEqual(ai_service._parse_sentiment("0.8"), 0.8)
        self.assertEqual(ai_service._parse_sentiment('{"score": -0.5}'), -0.5)
        self.assertEqual(ai_service._parse_sentiment("80%"), 0.8)
        self.assertIsNone(ai_service._parse_sentiment("无法判断"))
