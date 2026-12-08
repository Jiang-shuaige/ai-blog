"""中文文本处理工具：分词、停用词、关键词抽取、句子切分。

AI 服务与推荐引擎共用这一层，避免两套分词逻辑导致语义不一致。
"""

import logging
import re
from collections import Counter
from functools import lru_cache

import jieba
import jieba.analyse

# 降低 jieba 首次加载词典时输出到 stderr 的日志噪音
jieba.setLogLevel(logging.WARNING)

STOPWORDS = {
    # 中文高频虚词
    "的", "了", "是", "我", "你", "他", "她", "它", "我们", "你们", "他们",
    "在", "有", "和", "与", "及", "或", "就", "都", "这", "那", "这个", "那个",
    "也", "不", "很", "非常", "还", "又", "被", "把", "让", "给", "对", "从",
    "到", "为", "以", "而", "但", "但是", "因为", "所以", "如果", "虽然",
    "可以", "一个", "一些", "什么", "怎么", "如何", "自己", "这样", "那样",
    "没有", "以及", "并且", "然后", "已经", "还是", "只是", "就是", "能够",
    "通过", "进行", "对于", "关于", "由于", "其中", "之后", "之前", "目前",
    # 英文常见停用词
    "the", "a", "an", "and", "or", "but", "is", "are", "was", "were",
    "be", "been", "to", "of", "in", "on", "for", "with", "as", "at",
    "by", "from", "it", "this", "that", "these", "those", "we", "you",
    "he", "she", "they", "i", "my", "our", "your", "their", "not",
}

_TOKEN_RE = re.compile(r"^[\w一-鿿]+$")
_SENTENCE_RE = re.compile(r"(?<=[。！？!?；;])\s*|\n+")


def normalize_text(text: str | None) -> str:
    if not text:
        return ""
    return text.replace("\r\n", "\n").replace("\r", "\n").strip()


def safe_truncate(text: str, max_chars: int) -> str:
    text = normalize_text(text)
    if max_chars <= 0 or len(text) <= max_chars:
        return text
    return text[:max_chars].rstrip()


@lru_cache(maxsize=8192)
def tokenize(text: str) -> tuple[str, ...]:
    """中文分词并过滤停用词/单字/标点，结果缓存以加速推荐计算。"""
    tokens = []
    for word in jieba.lcut(normalize_text(text).lower()):
        word = word.strip()
        if len(word) > 1 and word not in STOPWORDS and _TOKEN_RE.match(word):
            tokens.append(word)
    return tuple(tokens)


def split_sentences(text: str) -> list[str]:
    sentences = [s.strip() for s in _SENTENCE_RE.split(normalize_text(text)) if s.strip()]
    return sentences


def extract_keywords(text: str, top_k: int = 10) -> list[str]:
    """优先使用 jieba 的 TF-IDF 关键词抽取，异常时退化为词频统计。"""
    text = normalize_text(text)
    if not text:
        return []

    try:
        keywords = jieba.analyse.extract_tags(text, topK=top_k * 2)
    except Exception:  # pragma: no cover - 极少数词典异常场景
        keywords = []

    keywords = [
        word for word in keywords
        if len(word) > 1 and word not in STOPWORDS and _TOKEN_RE.match(word)
    ]
    if keywords:
        return list(dict.fromkeys(keywords))[:top_k]

    counter = Counter(tokenize(text))
    return [word for word, _ in counter.most_common(top_k)]
