import re
from collections import Counter
from typing import Any, Dict, Iterable, List


POSITIVE_WORDS = {
    "好吃", "推荐", "值得", "喜欢", "香", "安利", "不错", "棒", "实惠", "新鲜", "满意", "排队也值",
}
NEGATIVE_WORDS = {
    "贵", "难吃", "踩雷", "一般", "失望", "排队久", "不推荐", "服务差", "太咸", "太油", "翻车",
}

INTENT_RULES = {
    "taste": ["好吃", "难吃", "口味", "味道", "辣", "咸", "油", "香"],
    "price": ["贵", "便宜", "人均", "价格", "性价比", "优惠"],
    "service": ["服务", "态度", "上菜", "老板", "排队"],
    "environment": ["环境", "装修", "氛围", "干净", "卫生"],
    "location": ["地址", "交通", "停车", "地铁", "附近"],
    "recommendation": ["推荐", "求推荐", "安利", "哪家", "必吃", "值得"],
}

STOP_WORDS = {
    "的", "了", "和", "是", "就", "都", "在", "也", "很", "太", "还", "有", "我", "你", "他", "她", "它",
    "这个", "那个", "一个", "我们", "你们", "他们", "真的", "感觉", "就是", "可以", "还是", "没有",
}

INVALID_TOKENS = {
    "笑哭", "偷笑", "无辜", "飞吻", "害羞", "捂脸", "心心眼", "皱眉", "doge", "哭惹",
    "哈哈", "哈哈哈", "嘻嘻", "嘿嘿", "呜呜", "啊啊", "哇哇", "啦啦",
}

EMOJI_RE = re.compile(
    "["
    "\U0001F300-\U0001F5FF"
    "\U0001F600-\U0001F64F"
    "\U0001F680-\U0001F6FF"
    "\U0001F700-\U0001F77F"
    "\U0001F900-\U0001F9FF"
    "\U0001FA70-\U0001FAFF"
    "\u2600-\u26FF"
    "\u2700-\u27BF"
    "]+",
    flags=re.UNICODE,
)

XHS_EMOTICON_RE = re.compile(r"\[[^\[\]\n]{1,24}\]")
LAUGHTER_RE = re.compile(r"^[哈呵嘿嘻哇啊哦呜啦]{2,}$")


def classify_sentiment(text: str) -> str:
    if not text:
        return "neutral"

    pos = sum(1 for w in POSITIVE_WORDS if w in text)
    neg = sum(1 for w in NEGATIVE_WORDS if w in text)

    if pos > neg:
        return "positive"
    if neg > pos:
        return "negative"
    return "neutral"


def classify_intent(text: str) -> str:
    if not text:
        return "other"

    score = {intent: 0 for intent in INTENT_RULES}
    for intent, words in INTENT_RULES.items():
        for w in words:
            if w in text:
                score[intent] += 1

    best_intent = max(score, key=score.get)
    if score[best_intent] == 0:
        return "other"
    return best_intent


def _extract_tokens(texts: Iterable[str]) -> List[str]:
    tokens: List[str] = []
    for text in texts:
        if not text:
            continue

        cleaned = XHS_EMOTICON_RE.sub(" ", text)
        cleaned = EMOJI_RE.sub(" ", cleaned)

        cn_chunks = re.findall(r"[\u4e00-\u9fff]{2,}", cleaned)
        en_chunks = re.findall(r"[A-Za-z]{3,}", cleaned)

        for raw in cn_chunks + en_chunks:
            chunk = raw.lower()
            if chunk in STOP_WORDS or chunk in INVALID_TOKENS:
                continue
            if LAUGHTER_RE.match(chunk):
                continue
            if len(chunk) < 2 or len(chunk) > 20:
                continue
            tokens.append(chunk)
    return tokens


def build_report(keyword: str, posts: List[Dict[str, Any]], comments: List[Dict[str, Any]]) -> Dict[str, Any]:
    total_posts = len(posts)
    total_comments = len(comments)
    top_level = sum(1 for c in comments if c.get("level") == 1)
    sub_comments = sum(1 for c in comments if c.get("level") == 2)

    sentiment_counter = Counter(c.get("sentiment", "neutral") for c in comments)
    intent_counter = Counter(c.get("intent", "other") for c in comments)

    tokens = _extract_tokens(c.get("content", "") for c in comments)
    top_keywords = Counter(tokens).most_common(12)

    insights = []
    if intent_counter:
        top_intent, top_intent_count = intent_counter.most_common(1)[0]
        insights.append(f"评论主要关注点是 {top_intent}（{top_intent_count} 条）")

    if sentiment_counter:
        s, c = sentiment_counter.most_common(1)[0]
        insights.append(f"整体情绪偏向 {s}（{c} 条）")

    if total_posts > 0:
        avg_comments = round(total_comments / total_posts, 2)
    else:
        avg_comments = 0

    recommendations = [
        "优先针对高频意图优化内容：若 recommendation/price 占比高，可增加清晰价格与店铺对比。",
        "对负向评论中的具体槽点（如排队、服务、价格）做专题拆解，提升转化可信度。",
        "把高频词前 5 位纳入标题与标签策略，提高搜索匹配度。",
    ]

    return {
        "keyword": keyword,
        "summary": {
            "total_posts": total_posts,
            "total_comments": total_comments,
            "top_level_comments": top_level,
            "sub_comments": sub_comments,
            "avg_comments_per_post": avg_comments,
        },
        "sentiment": dict(sentiment_counter),
        "intent": dict(intent_counter),
        "top_keywords": [{"token": k, "count": v} for k, v in top_keywords],
        "insights": insights,
        "recommendations": recommendations,
    }
