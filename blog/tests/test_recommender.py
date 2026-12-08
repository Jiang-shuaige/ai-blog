from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase

from blog.models import BlogPost, Category
from blog.services.recommender import recommend_blogs, tfidf_similarity


class RecommenderTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user("alice", password="pass12345")
        self.category = Category.objects.create(name="技术")
        self.target = self.create_blog(
            "Django 学习笔记",
            "Django 模型 视图 模板 路由 数据库 迁移 测试 框架 开发 实践",
        )
        self.related = self.create_blog(
            "Django 实战教程",
            "Django 模型 视图 模板 路由 数据库 迁移 实战 教程 框架",
        )
        self.unrelated = self.create_blog(
            "篮球比赛观后感",
            "篮球 比赛 球员 得分 防守 训练 球队 教练 战术",
        )

    def create_blog(self, title, content, views=0):
        return BlogPost.objects.create(
            title=title,
            content=content,
            author=self.user,
            category=self.category,
            views=views,
        )

    def test_related_content_ranks_first(self):
        result = recommend_blogs(self.target, [self.related, self.unrelated], top_k=2)
        self.assertEqual(result[0], self.related)

    def test_empty_candidates(self):
        self.assertEqual(recommend_blogs(self.target, [], top_k=3), [])

    def test_top_k_zero(self):
        self.assertEqual(recommend_blogs(self.target, [self.related], top_k=0), [])

    def test_no_tokens_falls_back_to_popularity(self):
        target = self.create_blog("无意义标题", "的 了 是 我")
        low = self.create_blog("低热度", "的 了 是 我", views=1)
        high = self.create_blog("高热度", "的 了 是 我", views=100)

        result = recommend_blogs(target, [low, high], top_k=2)
        self.assertEqual(result[0], high)

    def test_result_is_cached(self):
        with patch(
            "blog.services.recommender.tfidf_similarity", return_value=[0.9, 0.1]
        ) as mocked:
            first = recommend_blogs(self.target, [self.related, self.unrelated], top_k=2)
            second = recommend_blogs(self.target, [self.related, self.unrelated], top_k=2)

        self.assertEqual([blog.pk for blog in first], [blog.pk for blog in second])
        self.assertEqual(mocked.call_count, 1)

    def test_tfidf_similarity_empty_documents(self):
        self.assertEqual(tfidf_similarity("Django", []), [])

    def test_tfidf_similarity_returns_one_score_per_document(self):
        scores = tfidf_similarity(
            "Django 模型 视图",
            ["Django 模型 视图", "篮球 比赛 球员"],
        )
        self.assertEqual(len(scores), 2)
        self.assertGreater(scores[0], scores[1])
