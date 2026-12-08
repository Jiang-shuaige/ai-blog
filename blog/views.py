import json
import logging

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login as auth_login
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.core.paginator import Paginator
from django.db.models import Count, F, Q
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .decorators import api_login_required, rate_limit
from .forms import BlogForm, CommentForm, RegisterForm
from .models import BlogPost, Category
from .services import (
    generate_summary,
    generate_title,
    polish_content,
    recommend_blogs,
)
from .tasks import analyze_comment_sentiment

logger = logging.getLogger(__name__)

PAGE_SIZE = 6


# ========== 前台页面 ==========
def index(request):
    query = request.GET.get("q", "").strip()
    category_id = request.GET.get("category", "").strip()
    sort = request.GET.get("sort", "new")

    blogs = (
        BlogPost.objects.select_related("author", "category")
        .annotate(comment_count=Count("comments"))
    )

    if query:
        blogs = blogs.filter(
            Q(title__icontains=query)
            | Q(content__icontains=query)
            | Q(summary__icontains=query)
        )

    if category_id.isdigit():
        blogs = blogs.filter(category_id=int(category_id))

    if sort == "hot":
        blogs = blogs.order_by("-views", "-create_time")
    elif sort == "discussed":
        blogs = blogs.order_by("-comment_count", "-create_time")
    else:
        sort = "new"
        blogs = blogs.order_by("-create_time")

    page_obj = Paginator(blogs, PAGE_SIZE).get_page(request.GET.get("page"))
    try:
        categories = cache.get_or_set(
            "blog:categories:v1", lambda: list(Category.objects.all()), 300
        )
    except Exception:  # 缓存不可用时不影响首页渲染
        logger.warning("读取分类缓存失败，回退到数据库查询", exc_info=True)
        categories = list(Category.objects.all())

    return render(
        request,
        "blog/index.html",
        {
            "page_obj": page_obj,
            "categories": categories,
            "query": query,
            "active_category": category_id,
            "sort": sort,
        },
    )


def blog_detail(request, pk):
    blog = get_object_or_404(
        BlogPost.objects.select_related("author", "category").prefetch_related(
            "comments__author"
        ),
        pk=pk,
    )

    # 同一 Session 只计一次阅读量，且用 F() 原子自增，避免并发覆盖
    viewed = request.session.get("viewed_blogs", [])
    if pk not in viewed:
        BlogPost.objects.filter(pk=pk).update(views=F("views") + 1)
        request.session["viewed_blogs"] = (viewed + [pk])[-200:]
        blog.views += 1

    comments = blog.comments.all()
    candidates = list(
        BlogPost.objects.exclude(pk=pk)
        .select_related("author", "category")
        .order_by("-create_time")[:100]
    )
    recommended_blogs = recommend_blogs(blog, candidates, top_k=3)

    return render(
        request,
        "blog/detail.html",
        {
            "blog": blog,
            "comments": comments,
            "recommended_blogs": recommended_blogs,
            "comment_form": CommentForm(),
        },
    )


@login_required
@require_POST
def add_comment(request, blog_id):
    blog = get_object_or_404(BlogPost, pk=blog_id)
    form = CommentForm(request.POST)
    if not form.is_valid():
        messages.error(request, form.errors.get("content", ["评论内容不合法"])[0])
        return redirect("blog_detail", pk=blog_id)

    comment = form.save(commit=False)
    comment.blog = blog
    comment.author = request.user
    comment.save()

    # 情感分析异步执行；未配置 Redis 时 Celery eager 会同步完成
    try:
        analyze_comment_sentiment.delay(comment.pk)
    except Exception:
        logger.exception("提交情感分析任务失败，评论已保存 comment_id=%s", comment.pk)

    messages.success(request, "评论发布成功")
    return redirect("blog_detail", pk=blog_id)


# ========== 博客管理 ==========
@login_required
def create_blog(request):
    if request.method == "POST":
        form = BlogForm(request.POST)
        if form.is_valid():
            blog = form.save(commit=False)
            blog.author = request.user
            if not blog.summary:
                try:
                    blog.summary = generate_summary(blog.content)
                except Exception:
                    logger.exception("自动生成摘要失败，使用空摘要")
            blog.save()
            messages.success(request, "博客发布成功")
            return redirect("blog_detail", pk=blog.pk)
    else:
        form = BlogForm()

    return render(request, "blog/create.html", {"form": form})


@login_required
def edit_blog(request, pk):
    blog = get_object_or_404(BlogPost, pk=pk)
    if not (request.user.is_staff or blog.author_id == request.user.pk):
        return HttpResponseForbidden("无权编辑该博客")

    if request.method == "POST":
        form = BlogForm(request.POST, instance=blog)
        if form.is_valid():
            form.save()
            messages.success(request, "博客已更新")
            return redirect("blog_detail", pk=blog.pk)
    else:
        form = BlogForm(instance=blog)

    return render(request, "blog/edit.html", {"form": form, "blog": blog})


@login_required
@require_POST
def delete_blog(request, pk):
    blog = get_object_or_404(BlogPost, pk=pk)
    if not (request.user.is_staff or blog.author_id == request.user.pk):
        return HttpResponseForbidden("无权删除该博客")
    blog.delete()
    messages.success(request, "博客已删除")
    return redirect("index")


# ========== 用户注册 ==========
def register(request):
    if request.user.is_authenticated:
        return redirect("index")

    if request.method == "POST":
        form = RegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            auth_login(request, user)
            messages.success(request, "注册成功，欢迎加入！")
            return redirect("index")
    else:
        form = RegisterForm()

    return render(request, "registration/register.html", {"form": form})


# ========== AI 接口 ==========
def _json_body(request):
    try:
        data = json.loads(request.body.decode("utf-8") or "{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _bad_request(message: str) -> JsonResponse:
    return JsonResponse({"error": message}, status=400)


@api_login_required
@require_POST
@rate_limit("ai-summary")
def ai_summary(request):
    data = _json_body(request)
    if data is None:
        return _bad_request("请求体必须是合法的 JSON")
    content = (data.get("content") or "").strip()
    if len(content) < 20:
        return _bad_request("正文至少 20 个字符才能生成摘要")

    try:
        summary = generate_summary(content)
    except Exception:
        logger.exception("AI 摘要接口异常")
        return JsonResponse({"error": "摘要生成失败，请稍后重试"}, status=500)
    return JsonResponse({"summary": summary})


@api_login_required
@require_POST
@rate_limit("ai-title")
def ai_optimize_title(request):
    data = _json_body(request)
    if data is None:
        return _bad_request("请求体必须是合法的 JSON")
    content = (data.get("content") or "").strip()
    original_title = (data.get("title") or "").strip()
    if len(content) < 10:
        return _bad_request("正文至少 10 个字符才能优化标题")

    try:
        title = generate_title(content, is_optimize=True, original_title=original_title)
    except Exception:
        logger.exception("AI 标题接口异常")
        return JsonResponse({"error": "标题优化失败，请稍后重试"}, status=500)
    return JsonResponse({"title": title})


@api_login_required
@require_POST
@rate_limit("ai-polish")
def ai_polish_content(request):
    data = _json_body(request)
    if data is None:
        return _bad_request("请求体必须是合法的 JSON")
    content = (data.get("content") or "").strip()
    if len(content) < 20:
        return _bad_request("正文至少 20 个字符才能润色")
    if len(content) > settings.AI_MAX_INPUT_CHARS:
        return _bad_request(
            f"内容过长（最多 {settings.AI_MAX_INPUT_CHARS} 字），请分段润色"
        )

    try:
        polished = polish_content(content)
    except Exception:
        logger.exception("AI 润色接口异常")
        return JsonResponse({"error": "内容润色失败，请稍后重试"}, status=500)
    return JsonResponse({"polished_content": polished})


# ========== 健康检查 ==========
def health(request):
    try:
        BlogPost.objects.exists()
        database = "ok"
        status = 200
    except Exception:
        logger.exception("健康检查：数据库不可用")
        database = "error"
        status = 503
    return JsonResponse({"status": "ok" if status == 200 else "degraded", "database": database}, status=status)
