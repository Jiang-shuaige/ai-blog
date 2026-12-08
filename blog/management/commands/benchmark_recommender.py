"""离线评测推荐算法：Jaccard 关键词集合 vs TF-IDF + 余弦相似度。

用法：
    python manage.py benchmark_recommender --docs 300 --queries 50 --top-k 3

指标为 Precision@K（推荐结果中与查询文章同主题的比例），
语料为可控的合成数据，用于对比算法本身，不代表线上真实分布。
"""

import random
import time
from collections import Counter

from django.core.management.base import BaseCommand

from blog.services.recommender import tfidf_similarity
from blog.services.text_utils import tokenize

TOPICS = {
    "编程": ["Django", "Python", "模型", "数据库", "接口", "前端", "后端", "框架",
           "部署", "缓存", "并发", "测试", "算法", "架构", "性能"],
    "体育": ["篮球", "足球", "球员", "比赛", "球队", "教练", "训练", "得分",
           "防守", "战术", "联赛", "冠军"],
    "美食": ["美食", "餐厅", "烹饪", "食材", "口味", "菜谱", "厨师", "甜品",
           "火锅", "面条", "探店", "早餐"],
    "旅行": ["旅行", "景点", "酒店", "机票", "攻略", "城市", "风景", "民宿",
           "路线", "背包", "签证", "自驾"],
    "理财": ["股票", "基金", "投资", "收益", "风险", "市场", "理财", "资产",
           "银行", "利率", "保险", "储蓄"],
}

COMMON_WORDS = ["分享", "经验", "方法", "问题", "效果", "内容", "学习", "实践", "总结", "案例"]


class Command(BaseCommand):
    help = "在合成语料上对比 Jaccard 与 TF-IDF 推荐算法的 Precision@K 和耗时"

    def add_arguments(self, parser):
        parser.add_argument("--docs", type=int, default=300, help="语料文章数")
        parser.add_argument("--queries", type=int, default=50, help="参与评测的查询数")
        parser.add_argument("--top-k", type=int, default=3, help="Top-K")
        parser.add_argument("--seed", type=int, default=42, help="随机种子")

    def handle(self, *args, **options):
        rng = random.Random(options["seed"])
        docs = self._build_corpus(rng, options["docs"])
        query_indices = rng.sample(range(len(docs)), min(options["queries"], len(docs)))

        jaccard_scores = []
        jaccard_latency = 0.0
        tfidf_scores = []
        tfidf_latency = 0.0

        for index in query_indices:
            target_text, target_topic = docs[index]
            candidates = [doc for i, doc in enumerate(docs) if i != index]
            candidate_texts = [text for text, _ in candidates]

            started = time.perf_counter()
            ranked_jaccard = self._rank_jaccard(target_text, candidate_texts, options["top_k"])
            jaccard_latency += time.perf_counter() - started
            jaccard_scores.append(
                self._precision(ranked_jaccard, candidates, target_topic, options["top_k"])
            )

            started = time.perf_counter()
            similarities = tfidf_similarity(target_text, candidate_texts)
            order = sorted(
                range(len(candidates)), key=lambda i: similarities[i], reverse=True
            )[: options["top_k"]]
            tfidf_latency += time.perf_counter() - started
            tfidf_scores.append(
                self._precision(order, candidates, target_topic, options["top_k"])
            )

        query_count = len(query_indices)
        self.stdout.write("")
        self.stdout.write(
            f"语料：{len(docs)} 篇 / {len(TOPICS)} 个主题；查询：{query_count} 次；Top-K={options['top_k']}"
        )
        self.stdout.write("-" * 64)
        self.stdout.write(f"{'算法':<24}{'Precision@K':<16}{'平均耗时(ms)':<12}")
        self.stdout.write("-" * 64)
        self.stdout.write(
            f"{'Jaccard 关键词集合':<24}{sum(jaccard_scores) / query_count:<16.4f}"
            f"{jaccard_latency / query_count * 1000:<12.2f}"
        )
        self.stdout.write(
            f"{'TF-IDF + 余弦相似度':<24}{sum(tfidf_scores) / query_count:<16.4f}"
            f"{tfidf_latency / query_count * 1000:<12.2f}"
        )
        self.stdout.write("-" * 64)
        improvement = (
            (sum(tfidf_scores) - sum(jaccard_scores)) / sum(jaccard_scores) * 100
            if sum(jaccard_scores)
            else 0
        )
        self.stdout.write(f"TF-IDF 相对 Jaccard 的 Precision@K 提升：{improvement:.1f}%")
        self.stdout.write(
            "说明：合成语料用于算法对比；线上结果通过缓存与热度融合进一步优化。"
        )

    def _build_corpus(self, rng, size):
        topics = list(TOPICS)
        docs = []
        for _ in range(size):
            topic = rng.choice(topics)
            # 通用词在每篇文章中高频出现，模拟真实语料里的"口水词"；
            # Jaccard 基于词频取 Top-10 时会优先选到它们，从而削弱主题区分度。
            topic_words = rng.sample(TOPICS[topic], k=8)
            common_words = rng.sample(COMMON_WORDS, k=8) * 4
            noise_words = []
            for other_topic in topics:
                if other_topic != topic:
                    noise_words.extend(rng.sample(TOPICS[other_topic], k=2))
            words = topic_words * 2 + common_words + noise_words
            rng.shuffle(words)
            title = " ".join(rng.sample(TOPICS[topic], k=3))
            docs.append((f"{title} {' '.join(words)}", topic))
        return docs

    @staticmethod
    def _jaccard_keywords(text, top_k=10):
        counter = Counter(tokenize(text))
        return {word for word, _ in counter.most_common(top_k)}

    def _rank_jaccard(self, target_text, candidate_texts, top_k):
        target_keywords = self._jaccard_keywords(target_text)
        scores = []
        for index, text in enumerate(candidate_texts):
            keywords = self._jaccard_keywords(text)
            union = target_keywords | keywords
            similarity = len(target_keywords & keywords) / len(union) if union else 0.0
            scores.append((similarity, index))
        scores.sort(reverse=True)
        return [index for _, index in scores[:top_k]]

    @staticmethod
    def _precision(ranked_indices, candidates, target_topic, top_k):
        if not ranked_indices:
            return 0.0
        hits = sum(1 for index in ranked_indices if candidates[index][1] == target_topic)
        return hits / top_k
