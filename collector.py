import datetime as dt
from typing import Any, Dict, List, Optional

from analytics import build_report, classify_intent, classify_sentiment
from storage import Storage
from xhs_mcp_client import XHSMCPClient


def _to_int(raw: Any) -> int:
    try:
        return int(str(raw).strip())
    except (TypeError, ValueError):
        return 0


def _flatten_comments(feed_id: str, comments: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    flat: List[Dict[str, Any]] = []

    for c in comments:
        content = c.get("content", "")
        sentiment = classify_sentiment(content)
        intent = classify_intent(content)

        top = {
            "feed_id": feed_id,
            "comment_id": c.get("id", ""),
            "parent_comment_id": None,
            "level": 1,
            "user_id": c.get("userInfo", {}).get("userId"),
            "user_name": c.get("userInfo", {}).get("nickname"),
            "content": content,
            "like_count": _to_int(c.get("likeCount", 0)),
            "created_time": c.get("createTime"),
            "ip_location": c.get("ipLocation", ""),
            "sentiment": sentiment,
            "intent": intent,
            "raw": c,
        }
        flat.append(top)

        for sub in c.get("subComments", []) or []:
            sub_content = sub.get("content", "")
            sub_sentiment = classify_sentiment(sub_content)
            sub_intent = classify_intent(sub_content)

            sub_item = {
                "feed_id": feed_id,
                "comment_id": sub.get("id", ""),
                "parent_comment_id": c.get("id", ""),
                "level": 2,
                "user_id": sub.get("userInfo", {}).get("userId"),
                "user_name": sub.get("userInfo", {}).get("nickname"),
                "content": sub_content,
                "like_count": _to_int(sub.get("likeCount", 0)),
                "created_time": sub.get("createTime"),
                "ip_location": sub.get("ipLocation", ""),
                "sentiment": sub_sentiment,
                "intent": sub_intent,
                "raw": sub,
            }
            flat.append(sub_item)

    return flat


class XHSCollectorService:
    def __init__(self, mcp_url: str, storage: Storage, ai_assistant: Optional[Any] = None):
        self.client = XHSMCPClient(mcp_url, request_timeout_seconds=90)
        self.storage = storage
        self.ai_assistant = ai_assistant

    def collect(self, keyword: str, post_limit: int) -> Dict[str, Any]:
        created_at = dt.datetime.now().isoformat(timespec="seconds")
        job_id = self.storage.create_job(keyword=keyword, post_limit=post_limit, created_at=created_at)

        try:
            search_data = self.client.call_tool(
                "search_feeds",
                {
                    "keyword": keyword,
                    "filters": {
                        "location": "不限",
                        "note_type": "不限",
                        "publish_time": "不限",
                        "search_scope": "不限",
                        "sort_by": "综合",
                    },
                },
            )

            feeds = search_data.get("feeds", [])
            note_feeds = [f for f in feeds if f.get("modelType") == "note"]
            candidate_feeds = note_feeds[: max(post_limit * 4, post_limit)]

            posts: List[Dict[str, Any]] = []
            comments_all: List[Dict[str, Any]] = []
            skipped_feeds: List[str] = []

            for feed in candidate_feeds:
                if len(posts) >= post_limit:
                    break

                feed_id = feed.get("id")
                xsec_token = feed.get("xsecToken")
                if not feed_id or not xsec_token:
                    continue

                try:
                    detail = self.client.call_tool(
                        "get_feed_detail",
                        {
                            "feed_id": feed_id,
                            "xsec_token": xsec_token,
                            "load_all_comments": True,
                            "click_more_replies": True,
                            "scroll_speed": "normal",
                            "limit": 200,
                            "reply_limit": 1000,
                        },
                    )
                except Exception:  # noqa: BLE001
                    skipped_feeds.append(feed_id)
                    continue

                note = detail.get("data", {}).get("note", {})
                comments = detail.get("data", {}).get("comments", {}).get("list", [])
                if not note:
                    skipped_feeds.append(feed_id)
                    continue

                post = {
                    "feed_id": feed_id,
                    "xsec_token": xsec_token,
                    "title": note.get("title") or feed.get("noteCard", {}).get("displayTitle", ""),
                    "author": note.get("user", {}).get("nickname") or feed.get("noteCard", {}).get("user", {}).get("nickname", ""),
                    "like_count": _to_int(note.get("interactInfo", {}).get("likedCount", 0)),
                    "comment_count": _to_int(note.get("interactInfo", {}).get("commentCount", 0)),
                    "collect_count": _to_int(note.get("interactInfo", {}).get("collectedCount", 0)),
                    "raw": detail,
                }
                posts.append(post)

                comments_all.extend(_flatten_comments(feed_id=feed_id, comments=comments))

            self.storage.save_posts(job_id, posts)
            self.storage.save_comments(job_id, comments_all)

            report = build_report(keyword=keyword, posts=posts, comments=comments_all)
            report["job_id"] = job_id
            report["skipped_inaccessible_feeds"] = skipped_feeds
            report["ai_enabled"] = bool(self.ai_assistant and getattr(self.ai_assistant, "enabled", False))

            if report["ai_enabled"]:
                try:
                    ai_section = self.ai_assistant.build_report_enhancement(
                        keyword=keyword,
                        base_report=report,
                        posts=posts,
                        comments=comments_all,
                    )
                    report.update(ai_section)
                except Exception as exc:  # noqa: BLE001
                    report["ai_error"] = str(exc)

            self.storage.mark_job_done(job_id, report)
            return self.storage.get_job(job_id) or {"id": job_id, "report": report}

        except Exception as exc:  # noqa: BLE001
            self.storage.mark_job_failed(job_id, str(exc))
            raise
