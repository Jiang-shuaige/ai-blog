"""基于内容的博客推荐。

方案：jieba 分词 -> TF-IDF 向量化 -> 余弦相似度；
再以 0.85/0.15 的权重融合热度（对数归一化），缓解新文章冷启动与
纯文本相似度忽略内容质量的问题。结果写入缓存，避免每次详情页重复计算。
"""

import logging
import math

from django.core.cache import cache
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from ..models import BlogPost
from .text_utils import normalize_text, tokenize

logger = logging.getLogger(__name__)

CONTENT_WEIGHT = 0.85
POPULARITY_WEIGHT = 0.15
RECOMMEND_CACHE_TTL = 300


def tfidf_similarity(target_text: str, documents: list[str]) -> list[float]:
    """计算目标文本与候选文档集合的余弦相似度，返回与 documents 等长的列表。"""
    if not documents:
        return []

    corpus = [normalize_text(target_text)] + [normalize_text(doc) for doc in documents]
    try:
        vectorizer = TfidfVectorizer(
            tokenizer=tokenize,
            token_pattern=None,
            lowercase=False,
            sublinear_tf=True,
        )
        matrix = vectorizer.fit_transform(corpus)
    except ValueError:
        # 空词表（例如全部是单字/停用词）时退化为零相似度
        return [0.0] * len(documents)

    return cosine_similarity(matrix[0:1], matrix[1:]).ravel().tolist()


def _cache_signature(candidates: list[BlogPost]) -> str:
    latest = max((blog.update_time for blog in candidates), default=None)
    return f"{len(candidates)}:{latest.isoformat() if latest else '-'}"


def recommend_blogs(target_blog, all_blogs=None, top_k: int = 3) -> list[BlogPost]:
    if top_k <= 0:
        return []

    if all_blogs is None:
        candidates = list(
            BlogPost.objects.exclude(pk=target_blog.pk)
            .select_related("author", "category")
            .order_by("-create_time")[:200]
        )
    else:
        candidates = [blog for blog in all_blogs if blog.pk != target_blog.pk]

    if not candidates:
        return []

    signature = _cache_signature(candidates)
    cache_key = f"recommend:v2:{target_blog.pk}:{top_k}:{signature}"
    try:
        cached_ids = cache.get(cache_key)
    except Exception:  # pragma: no cover
        cached_ids = None
    if cached_ids:
        by_id = {blog.pk: blog for blog in candidates}
        cached_blogs = [by_id[pk] for pk in cached_ids if pk in by_id]
        if cached_blogs:
            return cached_blogs

    target_text = f"{target_blog.title} {target_blog.content}"
    documents = [f"{blog.title} {blog.content}" for blog in candidates]
    similarities = tfidf_similarity(target_text, documents)

    max_views = max((blog.views for blog in candidates), default=0)
    log_max = math.log1p(max_views) if max_views > 0 else 0.0

    scored: list[tuple[float, BlogPost]] = []
    for blog, similarity in zip(candidates, similarities, strict=True):
        popularity = math.log1p(max(blog.views, 0)) / log_max if log_max else 0.0
        score = CONTENT_WEIGHT * similarity + POPULARITY_WEIGHT * popularity
        scored.append((score, blog))

    scored.sort(key=lambda item: (item[0], item[1].create_time), reverse=True)
    recommended = [blog for _, blog in scored[:top_k]]

    try:
        cache.set(cache_key, [blog.pk for blog in recommended], RECOMMEND_CACHE_TTL)
    except Exception:  # pragma: no cover
        logger.warning("写入推荐缓存失败", exc_info=True)

    return recommended
