import math
import re

from django.contrib.auth.models import User
from django.db import models
from django.urls import reverse


class Category(models.Model):
    name = models.CharField(max_length=100, unique=True, verbose_name="分类名称")
    create_time = models.DateTimeField(auto_now_add=True, verbose_name="创建时间")

    class Meta:
        verbose_name = "分类"
        verbose_name_plural = "分类"
        ordering = ["name"]

    def __str__(self):
        return self.name


class BlogPost(models.Model):
    title = models.CharField(max_length=200, verbose_name="标题")
    content = models.TextField(verbose_name="内容")
    summary = models.TextField(blank=True, null=True, verbose_name="摘要")
    author = models.ForeignKey(User, on_delete=models.CASCADE, verbose_name="作者")
    category = models.ForeignKey(
        Category, on_delete=models.SET_NULL, null=True, blank=True, verbose_name="分类"
    )
    create_time = models.DateTimeField(auto_now_add=True, verbose_name="创建时间")
    update_time = models.DateTimeField(auto_now=True, verbose_name="更新时间")
    views = models.IntegerField(default=0, verbose_name="阅读量")

    class Meta:
        verbose_name = "博客"
        verbose_name_plural = "博客"
        ordering = ["-create_time"]
        indexes = [
            models.Index(fields=["-create_time"], name="blog_created_idx"),
            models.Index(fields=["category", "-create_time"], name="blog_cat_created_idx"),
        ]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("blog_detail", kwargs={"pk": self.pk})

    @property
    def reading_time(self) -> int:
        """按中文 400 字/分钟估算阅读时长，至少 1 分钟。"""
        chinese_chars = len(re.findall(r"[一-龥]", self.content or ""))
        english_words = len(re.findall(r"[A-Za-z0-9]+", self.content or ""))
        units = chinese_chars + english_words
        return max(1, math.ceil(units / 400))


class Comment(models.Model):
    blog = models.ForeignKey(
        BlogPost, on_delete=models.CASCADE, related_name="comments", verbose_name="所属博客"
    )
    author = models.ForeignKey(User, on_delete=models.CASCADE, verbose_name="评论者")
    content = models.TextField(verbose_name="评论内容")
    create_time = models.DateTimeField(auto_now_add=True, verbose_name="创建时间")
    sentiment = models.FloatField(blank=True, null=True, verbose_name="情感得分")
    sentiment_analyzed = models.BooleanField(default=False, verbose_name="已完成情感分析")

    class Meta:
        verbose_name = "评论"
        verbose_name_plural = "评论"
        ordering = ["-create_time"]
        indexes = [models.Index(fields=["blog", "-create_time"], name="comment_blog_idx")]

    def __str__(self):
        return f"{self.author.username} 评论 {self.blog.title}"

    @property
    def sentiment_level(self) -> str:
        """返回模板可直接使用的语义化状态。"""
        if self.sentiment is None:
            return "pending"
        if self.sentiment > 0.3:
            return "positive"
        if self.sentiment < -0.3:
            return "negative"
        return "neutral"

    @property
    def sentiment_label(self) -> str:
        return {
            "positive": "积极",
            "negative": "消极",
            "neutral": "中性",
            "pending": "待分析",
        }[self.sentiment_level]
