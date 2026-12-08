from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from blog.models import BlogPost, Category, Comment


class ModelTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("alice", password="pass12345")
        self.category = Category.objects.create(name="技术")

    def test_reading_time_for_long_chinese_content(self):
        blog = BlogPost.objects.create(
            title="长文",
            content="字" * 800,
            author=self.user,
            category=self.category,
        )
        self.assertEqual(blog.reading_time, 2)

    def test_reading_time_minimum_one_minute(self):
        blog = BlogPost.objects.create(
            title="短文", content="字", author=self.user, category=self.category
        )
        self.assertEqual(blog.reading_time, 1)

    def test_get_absolute_url(self):
        blog = BlogPost.objects.create(
            title="测试", content="内容" * 20, author=self.user
        )
        self.assertEqual(blog.get_absolute_url(), reverse("blog_detail", args=[blog.pk]))

    def test_sentiment_labels(self):
        self.assertEqual(Comment(sentiment=0.5).sentiment_label, "积极")
        self.assertEqual(Comment(sentiment=0.0).sentiment_label, "中性")
        self.assertEqual(Comment(sentiment=-0.6).sentiment_label, "消极")
        self.assertEqual(Comment(sentiment=None).sentiment_label, "待分析")

    def test_sentiment_levels(self):
        self.assertEqual(Comment(sentiment=0.31).sentiment_level, "positive")
        self.assertEqual(Comment(sentiment=-0.31).sentiment_level, "negative")
        self.assertEqual(Comment(sentiment=0.1).sentiment_level, "neutral")
        self.assertEqual(Comment(sentiment=None).sentiment_level, "pending")
