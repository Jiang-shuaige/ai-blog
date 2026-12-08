from django.contrib.auth import views as auth_views
from django.urls import path

from . import views
from .forms import LoginForm

urlpatterns = [
    path("", views.index, name="index"),
    # 博客管理
    path("blog/create/", views.create_blog, name="create_blog"),
    path("blog/<int:pk>/", views.blog_detail, name="blog_detail"),
    path("blog/<int:pk>/edit/", views.edit_blog, name="edit_blog"),
    path("blog/<int:pk>/delete/", views.delete_blog, name="delete_blog"),
    path("blog/<int:blog_id>/comment/", views.add_comment, name="add_comment"),
    # AI 接口
    path("blog/ai/summary/", views.ai_summary, name="ai_summary"),
    path("blog/ai/optimize_title/", views.ai_optimize_title, name="ai_optimize_title"),
    path("blog/ai/polish/", views.ai_polish_content, name="ai_polish_content"),
    # 认证
    path(
        "login/",
        auth_views.LoginView.as_view(
            template_name="registration/login.html", authentication_form=LoginForm
        ),
        name="login",
    ),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("register/", views.register, name="register"),
    # 健康检查（供容器编排探针使用）
    path("healthz/", views.health, name="health"),
]
