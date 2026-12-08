from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase, override_settings

from blog.models import BlogPost, Comment
from blog.tasks import analyze_comment_sentiment


@override_settings(DEEPSEEK_API_KEY="")
class SentimentTaskTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("alice", password="pass12345")
        self.blog = BlogPost.objects.create(
            title="Django 入门", content="Django 是一个 Web 框架。" * 10, author=self.user
        )
        self.comment = Comment.objects.create(
            blog=self.blog, author=self.user, content="这篇文章写得很好，学到了很多。"
        )

    def test_task_updates_sentiment(self):
        with patch("blog.tasks.analyze_sentiment", return_value=0.66) as mocked:
            analyze_comment_sentiment.apply(args=[self.comment.pk])

        self.comment.refresh_from_db()
        self.assertEqual(self.comment.sentiment, 0.66)
        self.assertTrue(self.comment.sentiment_analyzed)
        mocked.assert_called_once_with(self.comment.content)

    def test_missing_comment_does_not_raise(self):
        analyze_comment_sentiment.apply(args=[999999])

    def test_already_analyzed_comment_is_skipped(self):
        self.comment.sentiment = 0.5
        self.comment.sentiment_analyzed = True
        self.comment.save(update_fields=["sentiment", "sentiment_analyzed"])

        with patch("blog.tasks.analyze_sentiment") as mocked:
            analyze_comment_sentiment.apply(args=[self.comment.pk])

        mocked.assert_not_called()
