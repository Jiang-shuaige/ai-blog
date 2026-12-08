# AI Blog · 基于 Django 与 DeepSeek AI 的智能博客系统开发

![Python](https://img.shields.io/badge/Python-3.12-blue)
![Django](https://img.shields.io/badge/Django-5.2-092e20)
![Tests](https://img.shields.io/badge/tests-71%20passed-brightgreen)
![License](https://img.shields.io/badge/license-MIT-lightgrey)

一个把大语言模型真正落到内容管理系统里的个人博客项目：AI 摘要、标题优化、正文润色、
评论情感分析与相关内容推荐，全部具备**失败降级**能力；配套单元测试、CI、Docker 部署与
可复现的推荐算法离线评测。

> 这个仓库同时是一份可写入简历的项目材料，简历措辞与面试追问见
> [docs/简历项目经历.md](docs/简历项目经历.md)。

---

## 目录

- [功能特性](#功能特性)
- [技术栈](#技术栈)
- [系统架构](#系统架构)
- [核心设计](#核心设计)
- [快速开始](#快速开始)
- [环境变量](#环境变量)
- [AI 接口](#ai-接口)
- [推荐算法离线评测](#推荐算法离线评测)
- [测试与 CI](#测试与-ci)
- [目录结构](#目录结构)
- [已知限制与后续规划](#已知限制与后续规划)
- [安全提示](#安全提示)

---

## 功能特性

**内容管理**
- 用户注册 / 登录 / 登出，作者权限控制（仅作者或管理员可编辑、删除）
- 博文发布、编辑、删除，分类筛选、关键词搜索、按时间/阅读量/评论数排序、分页
- 评论发布与展示，后台管理（Django Admin）

**AI 能力**
- **AI 摘要**：发布时自动生成，也可在编辑器中一键生成
- **AI 标题优化**：结合正文与原标题生成更有吸引力的标题
- **AI 内容润色**：修正错别字、病句，保留原意与段落结构
- **评论情感分析**：输出 `-1 ~ 1` 分数，展示积极 / 中性 / 消极标签
- **相关内容推荐**：jieba 分词 + TF-IDF + 余弦相似度，融合热度加权

**工程化**
- LLM 调用超时、重试、熔断、结果缓存、用户级限流
- 三级降级：LLM → 本地算法（抽取式摘要 / SnowNLP / 原文）→ 功能不中断
- Celery + Redis 异步任务；本地无 Redis 时自动 eager 同步执行
- 环境变量管理密钥，CSRF 防护，阅读量 Session 去重 + 原子自增
- 71 个单元测试、GitHub Actions CI、Docker Compose 一键部署

## 技术栈

| 层次 | 选型 |
| --- | --- |
| Web 框架 | Django 5.2（MTV、ORM、Auth、Admin、Test） |
| 前端 | Django Template、Bootstrap 5.3、原生 Fetch API |
| AI | DeepSeek API（OpenAI 兼容协议）、openai SDK |
| NLP | jieba（分词 / TF-IDF 关键词）、SnowNLP（本地情感分析）、scikit-learn |
| 异步 | Celery 5、Redis 7 |
| 数据库 / 缓存 | SQLite（默认）、Redis / LocMem |
| 部署 | Gunicorn、Whitenoise、Docker、Docker Compose |
| 质量 | Django TestCase、unittest.mock、GitHub Actions |

## 系统架构

```mermaid
flowchart LR
    U[Browser] -->|HTTP| W[Django Views]
    W --> DB[(SQLite)]
    W --> C[(Cache<br/>Redis / LocMem)]
    W -->|发布评论| Q[Celery Task]
    Q --> R[(Redis Broker)]
    Q --> A[AI Service]
    W -->|摘要/标题/润色| A
    A -->|OpenAI 兼容协议| D[DeepSeek API]
    A -. 失败降级 .-> F[本地算法<br/>jieba / SnowNLP]
    Q --> DB
```

请求路径遵循同一原则：**先查缓存，再调模型，输出校验，失败降级**。

## 核心设计

### 1. LLM 服务层（`blog/services/llm_client.py`、`ai_service.py`）

- 通过 `openai` SDK + `base_url=https://api.deepseek.com` 接入 DeepSeek。原项目使用的
  `deepseek-sdk` 调用方式不可用，导致所有 AI 功能实际都在走降级；本次改为官方兼容协议。
- **超时与重试**：`AI_TIMEOUT` / `AI_MAX_RETRIES` 可配置，SDK 层指数退避。
- **熔断**：连续失败 3 次后开启 60 秒熔断，期间直接走本地算法，避免请求堆积；成功一次即
  重置失败计数。
- **结果缓存**：`sha256(model + operation + text)` 作为 key，默认缓存 7 天；只缓存**成功**
  结果，降级结果不缓存，避免模型恢复后仍返回旧降级内容。
- **输出校验**：摘要长度、标题引号/前缀、情感分数范围、润色前后长度比例均做校验，异常
  输出回退本地算法，防止模型跑题或截断污染数据。
- **提示词注入防护**：正文包裹在 `<article>` 标签中，system prompt 明确声明其中的指令
  只是文章内容，不得改变任务。
- **用户级限流**：基于缓存实现固定窗口计数（默认 30 次/小时/用户），返回 `429` 与
  `Retry-After`，部署 Redis 后多实例共享计数。

### 2. 推荐引擎（`blog/services/recommender.py`）

- jieba 分词并过滤停用词，使用 TF-IDF 向量化，计算余弦相似度。
- 融合热度：`score = 0.85 × 内容相似度 + 0.15 × 对数归一化阅读量`，缓解纯文本相似度忽略
  内容质量的问题。
- 推荐结果按 `(目标文章, 候选集签名)` 缓存 5 分钟，避免详情页重复计算。
- 无有效词表时自动退化为按热度排序，保证任何数据下都有可解释的推荐结果。

### 3. 异步情感分析（`blog/tasks.py`）

- 评论保存后立即返回，`analyze_comment_sentiment` 交由 Celery 分析，失败自动重试 2 次。
- `sentiment_analyzed` 字段记录处理状态，页面在完成前展示“分析中”。
- 未配置 Redis 时 `CELERY_TASK_ALWAYS_EAGER=True`，本地同步执行，开发与测试无需额外服务。

### 4. 性能与安全

- 列表页 `select_related + annotate` 消除 N+1，详情页 `prefetch_related` 预取评论作者。
- 阅读量使用 `F('views') + 1` 原子更新，并按 Session 去重，避免并发覆盖与刷新刷量。
- 分页、搜索、分类筛选均在数据库层完成，不把全量数据拉到内存。
- 密钥全部走环境变量；AI 接口保留 CSRF 校验（原实现 `@csrf_exempt` 已移除）。
- 生产环境自动启用 HSTS、安全 Cookie、`X-Content-Type-Options` 等响应头。

## 快速开始

### 本地运行（零外部依赖）

```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS / Linux
# source .venv/bin/activate

pip install -r requirements.txt

# 复制并填写环境变量（至少填写 DEEPSEEK_API_KEY 才能启用在线 AI）
copy .env.example .env       # Windows
# cp .env.example .env       # macOS / Linux

python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

访问 <http://127.0.0.1:8000/>。未配置 `DEEPSEEK_API_KEY` 时，所有 AI 功能会自动使用本地
降级算法，页面仍可完整体验。

### Docker Compose（Web + Worker + Redis）

```bash
copy .env.example .env
# 编辑 .env：设置 DJANGO_SECRET_KEY、DEEPSEEK_API_KEY
docker compose up --build
```

- Web：<http://localhost:8000/>
- 健康检查：<http://localhost:8000/healthz/>
- 首次启动自动执行 `migrate`；SQLite 数据保存在 `app_data` 卷中。

> 生产环境请把 `DJANGO_DEBUG` 设为 `False`、配置 HTTPS 域名到
> `DJANGO_ALLOWED_HOSTS` / `DJANGO_CSRF_TRUSTED_ORIGINS`，并将 `SESSION_COOKIE_SECURE`、
> `CSRF_COOKIE_SECURE` 设为 `True`。

## 环境变量

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `DJANGO_SECRET_KEY` | 仅 DEBUG 下有开发兜底 | 生产必填 |
| `DJANGO_DEBUG` | `True` | 生产设为 `False` |
| `DJANGO_ALLOWED_HOSTS` | `localhost,127.0.0.1,testserver` | 逗号分隔 |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | 空 | 生产填写完整 origin |
| `DEEPSEEK_API_KEY` | 空 | 为空时走本地降级 |
| `DEEPSEEK_BASE_URL` | `https://api.deepseek.com` | OpenAI 兼容地址 |
| `DEEPSEEK_MODEL` | `deepseek-chat` | 模型名 |
| `AI_TIMEOUT` | `20` | 单次调用超时（秒） |
| `AI_MAX_RETRIES` | `1` | SDK 重试次数 |
| `AI_CACHE_TTL` | `604800` | AI 结果缓存秒数，0 关闭 |
| `AI_RATE_LIMIT_PER_HOUR` | `30` | 每用户每小时 AI 调用上限 |
| `AI_MAX_INPUT_CHARS` | `6000` | 单次送入模型的正文上限 |
| `REDIS_URL` | 空 | 为空使用 LocMem + Celery eager |
| `CELERY_TASK_ALWAYS_EAGER` | 未配置 Redis 时为 `True` | 同步执行异步任务 |
| `DATABASE_PATH` | `BASE_DIR/db.sqlite3` | 容器中挂载持久化卷 |
| `SESSION_COOKIE_SECURE` / `CSRF_COOKIE_SECURE` | 非 DEBUG 时 `True` | 本地 HTTP 可设为 `False` |
| `SECURE_SSL_REDIRECT` | `False` | 由反向代理处理 HTTPS 时可保持 `False` |

## AI 接口

所有接口要求登录，`POST` + `application/json`，并启用 CSRF 与限流。

| 方法 | 路径 | 请求体 | 响应 |
| --- | --- | --- | --- |
| POST | `/blog/ai/summary/` | `{"content": "..."}` | `{"summary": "..."}` |
| POST | `/blog/ai/optimize_title/` | `{"title": "...", "content": "..."}` | `{"title": "..."}` |
| POST | `/blog/ai/polish/` | `{"content": "..."}` | `{"polished_content": "..."}` |
| GET | `/healthz/` | — | `{"status": "ok", "database": "ok"}` |

常见状态码：`400` 参数不合法、`401` 未登录、`405` 方法错误、`429` 触发限流、`500` 服务异常。

## 推荐算法离线评测

内置可复现的合成语料评测命令，对比原项目的 Jaccard 关键词集合与新的 TF-IDF + 余弦相似度：

```bash
python manage.py benchmark_recommender --docs 500 --queries 100 --top-k 3
```

在本机（Python 3.12）实测结果：

| 算法 | Precision@3 | 平均耗时 |
| --- | --- | --- |
| Jaccard 关键词集合（原方案） | 0.7300 | 14.84 ms |
| TF-IDF + 余弦相似度（现方案） | **1.0000** | **9.10 ms** |

> 说明：语料为 500 篇 / 5 个主题的合成数据，用于对比算法本身；P@3 的绝对值不代表线上真实
> 分布。线上推荐还叠加了热度加权与 5 分钟结果缓存。

## 测试与 CI

```bash
python manage.py test --verbosity 2
python manage.py makemigrations --check --dry-run
python manage.py check
```

当前 **71 个测试全部通过**，覆盖：

- AI 服务：缓存命中、输出清洗、异常降级、情感分数解析与截断
- LLM 客户端：熔断开启/恢复、空响应、未配置密钥
- 推荐引擎：相关文章排序、热度兜底、缓存、空语料
- 视图：登录权限、CRUD、搜索/分类/排序/分页、阅读量去重、评论、AI 接口、CSRF、限流
- Celery 任务：情感写回、重复任务跳过、评论不存在
- 模型：阅读时长、情感标签

CI 配置见 [`.github/workflows/ci.yml`](.github/workflows/ci.yml)。

## 目录结构

```
ai_blog/
├── ai_blog/                 # 项目配置、URL、Celery 入口
├── blog/
│   ├── services/            # AI 服务层（LLM 客户端、AI 能力、推荐、文本工具）
│   ├── tests/               # 71 个单元测试
│   ├── management/commands/ # benchmark_recommender 评测命令
│   ├── models.py            # BlogPost / Category / Comment
│   ├── views.py             # 页面与 AI 接口
│   ├── forms.py             # 注册、博客、评论表单
│   ├── tasks.py             # Celery 情感分析任务
│   ├── decorators.py        # 登录 JSON 校验、限流
│   └── migrations/
├── templates/               # Bootstrap 5 响应式模板
├── docs/简历项目经历.md      # 简历措辞、面试追问
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
└── .env.example
```

## 已知限制与后续规划

- 默认 SQLite 适合个人博客与演示；多用户高并发场景应切换 PostgreSQL（安装 `psycopg`，
  在 settings 中替换数据库引擎即可，ORM 查询本身无需改动）。
- 推荐目前为单机内存/Redis 缓存 + 全量候选计算；文章规模上万后建议引入向量检索
  （pgvector / Milvus）并做离线索引。
- 限流为固定窗口算法，允许窗口边界双倍突发；可升级为滑动窗口或令牌桶。
- 阅读量去重依赖 Session，清除 Cookie 后仍可重复计数；可结合 IP/UA 指纹或 Redis
  HyperLogLog 做近似统计。
- 可继续扩展：AI 流式输出（SSE）、文章自动打标签、评论审核、全文检索（PostgreSQL
  `SearchVector`）。

## 安全提示

旧版 `settings.py` 中曾硬编码 DeepSeek API Key（已随仓库/压缩包泄露）。本版本已改为
环境变量读取，`.env` 已加入 `.gitignore`。**请立即到 DeepSeek 控制台吊销旧 Key 并重新
生成**，再把新 Key 写入本地 `.env`，不要提交到 Git。

---

如果这个项目对你有帮助，欢迎 Star。简历措辞与面试准备见
[docs/简历项目经历.md](docs/简历项目经历.md)。
