import json
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from blog.models import BlogPost, Category, Comment


@override_settings(DEEPSEEK_API_KEY="", AI_RATE_LIMIT_PER_HOUR=1000)
class BlogViewTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(
            "alice", password="pass12345", email="alice@example.com"
        )
        self.other = User.objects.create_user("bob", password="pass12345")
        self.category = Category.objects.create(name="技术")
        self.blog = BlogPost.objects.create(
            title="Django 入门指南",
            content="Django 是一个用于快速开发 Web 应用的 Python 框架，强调简洁和可维护性。",
            summary="一篇 Django 入门文章。",
            author=self.user,
            category=self.category,
        )

    # ---------- 列表 / 搜索 / 分页 ----------
    def test_index_lists_posts(self):
        response = self.client.get(reverse("index"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.blog.title)
        self.assertEqual(response.context["page_obj"].paginator.count, 1)

    def test_search_filters_posts(self):
        other = BlogPost.objects.create(
            title="篮球比赛观后感",
            content="篮球 比赛 球员 得分 防守 训练 战术 球队 教练。",
            author=self.user,
        )
        response = self.client.get(reverse("index"), {"q": "篮球"})
        self.assertContains(response, other.title)
        self.assertNotContains(response, self.blog.title)

    def test_category_filter(self):
        life = Category.objects.create(name="生活")
        other = BlogPost.objects.create(
            title="周末生活记录", content="周末 生活 记录 美食 旅行 电影。",
            author=self.user, category=life,
        )
        response = self.client.get(reverse("index"), {"category": self.category.pk})
        self.assertContains(response, self.blog.title)
        self.assertNotContains(response, other.title)

    def test_sort_by_hot(self):
        hot = BlogPost.objects.create(
            title="热门文章", content="热门 文章 内容 分享 经验 总结。",
            author=self.user, views=999,
        )
        response = self.client.get(reverse("index"), {"sort": "hot"})
        self.assertEqual(response.context["page_obj"].object_list[0], hot)

    def test_pagination(self):
        for index in range(6):
            BlogPost.objects.create(
                title=f"补充文章 {index}",
                content="这是一篇用于分页测试的文章内容，长度足够。",
                author=self.user,
            )
        first_page = self.client.get(reverse("index"))
        second_page = self.client.get(reverse("index"), {"page": 2})
        self.assertEqual(first_page.context["page_obj"].paginator.count, 7)
        self.assertEqual(len(first_page.context["page_obj"].object_list), 6)
        self.assertEqual(len(second_page.context["page_obj"].object_list), 1)

    # ---------- 详情 / 阅读量 ----------
    def test_detail_increments_views_once_per_session(self):
        url = reverse("blog_detail", args=[self.blog.pk])
        self.client.get(url)
        self.client.get(url)
        self.blog.refresh_from_db()
        self.assertEqual(self.blog.views, 1)

        Client().get(url)
        self.blog.refresh_from_db()
        self.assertEqual(self.blog.views, 2)

    def test_detail_contains_recommendations(self):
        related = BlogPost.objects.create(
            title="Django 进阶",
            content="Django 模型 视图 模板 路由 数据库 迁移 实战 教程。",
            author=self.user,
        )
        response = self.client.get(reverse("blog_detail", args=[self.blog.pk]))
        self.assertContains(response, related.title)

    # ---------- 创建 / 编辑 / 删除 ----------
    def test_create_requires_login(self):
        response = self.client.get(reverse("create_blog"))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith("/login/"))

    def test_create_blog_generates_summary(self):
        self.client.login(username="alice", password="pass12345")
        response = self.client.post(
            reverse("create_blog"),
            {
                "title": "新文章标题",
                "category": self.category.pk,
                "content": "这是一篇足够长的文章正文内容，用于测试自动摘要功能是否正常工作。" * 2,
                "summary": "",
            },
        )
        new_blog = BlogPost.objects.latest("pk")
        self.assertRedirects(response, reverse("blog_detail", args=[new_blog.pk]))
        self.assertEqual(new_blog.author, self.user)
        self.assertTrue(new_blog.summary)

    def test_create_rejects_short_content(self):
        self.client.login(username="alice", password="pass12345")
        response = self.client.post(
            reverse("create_blog"),
            {"title": "标题", "category": self.category.pk, "content": "太短", "summary": ""},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "正文至少 20 个字符")
        self.assertEqual(BlogPost.objects.count(), 1)

    def test_edit_permission(self):
        self.client.login(username="bob", password="pass12345")
        response = self.client.get(reverse("edit_blog", args=[self.blog.pk]))
        self.assertEqual(response.status_code, 403)

    def test_edit_by_author(self):
        self.client.login(username="alice", password="pass12345")
        response = self.client.post(
            reverse("edit_blog", args=[self.blog.pk]),
            {
                "title": "更新后的标题",
                "category": self.category.pk,
                "content": self.blog.content,
                "summary": self.blog.summary,
            },
        )
        self.assertRedirects(response, reverse("blog_detail", args=[self.blog.pk]))
        self.blog.refresh_from_db()
        self.assertEqual(self.blog.title, "更新后的标题")

    def test_delete_permission(self):
        self.client.login(username="bob", password="pass12345")
        response = self.client.post(reverse("delete_blog", args=[self.blog.pk]))
        self.assertEqual(response.status_code, 403)
        self.assertTrue(BlogPost.objects.filter(pk=self.blog.pk).exists())

    def test_delete_by_author(self):
        self.client.login(username="alice", password="pass12345")
        response = self.client.post(reverse("delete_blog", args=[self.blog.pk]))
        self.assertRedirects(response, reverse("index"))
        self.assertFalse(BlogPost.objects.filter(pk=self.blog.pk).exists())

    # ---------- 评论 ----------
    def test_comment_requires_login(self):
        response = self.client.post(
            reverse("add_comment", args=[self.blog.pk]), {"content": "很棒"}
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Comment.objects.count(), 0)

    def test_comment_creation_enqueues_sentiment_task(self):
        self.client.login(username="alice", password="pass12345")
        with patch("blog.views.analyze_comment_sentiment.delay") as delay:
            response = self.client.post(
                reverse("add_comment", args=[self.blog.pk]),
                {"content": "写得很清楚，学到了！"},
            )

        self.assertRedirects(response, reverse("blog_detail", args=[self.blog.pk]))
        comment = Comment.objects.get(blog=self.blog)
        self.assertEqual(comment.author, self.user)
        delay.assert_called_once_with(comment.pk)

    def test_empty_comment_is_rejected(self):
        self.client.login(username="alice", password="pass12345")
        response = self.client.post(
            reverse("add_comment", args=[self.blog.pk]), {"content": "   "}
        )
        self.assertRedirects(response, reverse("blog_detail", args=[self.blog.pk]))
        self.assertEqual(Comment.objects.count(), 0)

    def test_comment_get_method_not_allowed(self):
        self.client.login(username="alice", password="pass12345")
        response = self.client.get(reverse("add_comment", args=[self.blog.pk]))
        self.assertEqual(response.status_code, 405)

    # ---------- AI 接口 ----------
    def _post_json(self, url, payload):
        return self.client.post(
            url, data=json.dumps(payload), content_type="application/json"
        )

    def test_ai_endpoints_require_login_json(self):
        response = self._post_json(
            reverse("ai_summary"), {"content": "这是一段足够长的正文内容，用于测试登录校验。"}
        )
        self.assertEqual(response.status_code, 401)
        self.assertIn("error", response.json())

    def test_ai_endpoint_rejects_get(self):
        self.client.login(username="alice", password="pass12345")
        response = self.client.get(reverse("ai_summary"))
        self.assertEqual(response.status_code, 405)

    def test_ai_summary_success(self):
        self.client.login(username="alice", password="pass12345")
        content = "这是一段足够长的正文内容，用于测试 AI 摘要接口是否正常工作。" * 2
        with patch("blog.views.generate_summary", return_value="测试摘要") as mocked:
            response = self._post_json(reverse("ai_summary"), {"content": content})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["summary"], "测试摘要")
        mocked.assert_called_once_with(content)

    def test_ai_endpoint_rejects_invalid_json(self):
        self.client.login(username="alice", password="pass12345")
        response = self.client.post(
            reverse("ai_summary"), data="{bad json", content_type="application/json"
        )
        self.assertEqual(response.status_code, 400)

    def test_ai_endpoint_rejects_short_content(self):
        self.client.login(username="alice", password="pass12345")
        response = self._post_json(reverse("ai_summary"), {"content": "太短"})
        self.assertEqual(response.status_code, 400)

    def test_ai_title_success(self):
        self.client.login(username="alice", password="pass12345")
        with patch("blog.views.generate_title", return_value="新标题"):
            response = self._post_json(
                reverse("ai_optimize_title"),
                {"title": "旧标题", "content": "这段正文内容足够长，可以用来生成标题。"},
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["title"], "新标题")

    def test_ai_polish_success(self):
        self.client.login(username="alice", password="pass12345")
        content = "这是一段需要润色的正文内容，长度满足接口要求。" * 2
        with patch("blog.views.polish_content", return_value="润色后的内容"):
            response = self._post_json(reverse("ai_polish_content"), {"content": content})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["polished_content"], "润色后的内容")

    @override_settings(AI_RATE_LIMIT_PER_HOUR=2)
    def test_ai_rate_limit(self):
        cache.clear()
        self.client.login(username="alice", password="pass12345")
        content = "这是一段足够长的正文内容，用于测试接口限流逻辑。" * 2
        with patch("blog.views.generate_summary", return_value="摘要"):
            first = self._post_json(reverse("ai_summary"), {"content": content})
            second = self._post_json(reverse("ai_summary"), {"content": content})
            third = self._post_json(reverse("ai_summary"), {"content": content})

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(third.status_code, 429)
        self.assertIn("Retry-After", third)

    def test_ai_endpoint_enforces_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        content = "这是一段足够长的正文内容，用于验证 CSRF 防护是否生效。" * 2
        response = client.post(
            reverse("ai_summary"),
            data=json.dumps({"content": content}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 403)

    # ---------- 注册 / 登录 / 健康检查 ----------
    def test_register_creates_and_logs_in_user(self):
        response = self.client.post(
            reverse("register"),
            {
                "username": "charlie",
                "email": "charlie@example.com",
                "password1": "StrongPass!2345",
                "password2": "StrongPass!2345",
            },
        )
        self.assertRedirects(response, reverse("index"))
        user = User.objects.get(username="charlie")
        self.assertEqual(self.client.session["_auth_user_id"], str(user.pk))

    def test_register_rejects_duplicate_email(self):
        response = self.client.post(
            reverse("register"),
            {
                "username": "newuser",
                "email": "alice@example.com",
                "password1": "StrongPass!2345",
                "password2": "StrongPass!2345",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "该邮箱已被注册")

    def test_login_and_logout(self):
        response = self.client.post(
            reverse("login"), {"username": "alice", "password": "pass12345"}
        )
        self.assertRedirects(response, reverse("index"))

        response = self.client.post(reverse("logout"))
        self.assertRedirects(response, reverse("index"))

    def test_health_endpoint(self):
        response = self.client.get(reverse("health"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["database"], "ok")
