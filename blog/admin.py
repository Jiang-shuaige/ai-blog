from django.contrib import admin
from django.db.models import Count

from .models import BlogPost, Category, Comment


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "create_time")
    search_fields = ("name",)


@admin.register(BlogPost)
class BlogPostAdmin(admin.ModelAdmin):
    list_display = ("id", "title", "author", "category", "views", "comment_total", "create_time")
    list_filter = ("category", "author", "create_time")
    search_fields = ("title", "content", "summary")
    list_select_related = ("author", "category")
    readonly_fields = ("views", "create_time", "update_time")
    date_hierarchy = "create_time"

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(_comment_total=Count("comments"))

    @admin.display(description="评论数", ordering="_comment_total")
    def comment_total(self, obj):
        return obj._comment_total


@admin.register(Comment)
class CommentAdmin(admin.ModelAdmin):
    list_display = ("id", "author", "blog", "sentiment", "sentiment_label", "sentiment_analyzed", "create_time")
    list_filter = ("sentiment_analyzed", "create_time")
    search_fields = ("content", "author__username", "blog__title")
    list_select_related = ("author", "blog")
    date_hierarchy = "create_time"

    @admin.display(description="情感标签")
    def sentiment_label(self, obj):
        return obj.sentiment_label
