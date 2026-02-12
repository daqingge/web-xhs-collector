import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional


class Storage:
    def __init__(self, db_path: str):
        self.db_path = db_path
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        conn = self._connect()
        cur = conn.cursor()
        cur.executescript(
            """
            CREATE TABLE IF NOT EXISTS jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                keyword TEXT NOT NULL,
                post_limit INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                status TEXT NOT NULL,
                report_json TEXT,
                error_message TEXT
            );

            CREATE TABLE IF NOT EXISTS posts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id INTEGER NOT NULL,
                feed_id TEXT NOT NULL,
                xsec_token TEXT NOT NULL,
                title TEXT,
                author TEXT,
                like_count INTEGER,
                comment_count INTEGER,
                collect_count INTEGER,
                raw_json TEXT NOT NULL,
                UNIQUE(job_id, feed_id),
                FOREIGN KEY(job_id) REFERENCES jobs(id)
            );

            CREATE TABLE IF NOT EXISTS comments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id INTEGER NOT NULL,
                feed_id TEXT NOT NULL,
                comment_id TEXT NOT NULL,
                parent_comment_id TEXT,
                level INTEGER NOT NULL,
                user_id TEXT,
                user_name TEXT,
                content TEXT,
                like_count INTEGER,
                created_time INTEGER,
                ip_location TEXT,
                sentiment TEXT,
                intent TEXT,
                raw_json TEXT NOT NULL,
                UNIQUE(job_id, comment_id),
                FOREIGN KEY(job_id) REFERENCES jobs(id)
            );
            """
        )
        conn.commit()
        conn.close()

    def create_job(self, keyword: str, post_limit: int, created_at: str) -> int:
        conn = self._connect()
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO jobs(keyword, post_limit, created_at, status) VALUES(?, ?, ?, ?)",
            (keyword, post_limit, created_at, "running"),
        )
        job_id = cur.lastrowid
        conn.commit()
        conn.close()
        return int(job_id)

    def mark_job_done(self, job_id: int, report: Dict[str, Any]) -> None:
        conn = self._connect()
        conn.execute(
            "UPDATE jobs SET status = ?, report_json = ?, error_message = NULL WHERE id = ?",
            ("done", json.dumps(report, ensure_ascii=False), job_id),
        )
        conn.commit()
        conn.close()

    def mark_job_failed(self, job_id: int, error_message: str) -> None:
        conn = self._connect()
        conn.execute(
            "UPDATE jobs SET status = ?, error_message = ? WHERE id = ?",
            ("failed", error_message, job_id),
        )
        conn.commit()
        conn.close()

    def save_posts(self, job_id: int, posts: Iterable[Dict[str, Any]]) -> None:
        conn = self._connect()
        for post in posts:
            conn.execute(
                """
                INSERT OR REPLACE INTO posts(
                    job_id, feed_id, xsec_token, title, author,
                    like_count, comment_count, collect_count, raw_json
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    job_id,
                    post["feed_id"],
                    post["xsec_token"],
                    post.get("title"),
                    post.get("author"),
                    post.get("like_count", 0),
                    post.get("comment_count", 0),
                    post.get("collect_count", 0),
                    json.dumps(post.get("raw", {}), ensure_ascii=False),
                ),
            )
        conn.commit()
        conn.close()

    def save_comments(self, job_id: int, comments: Iterable[Dict[str, Any]]) -> None:
        conn = self._connect()
        for comment in comments:
            conn.execute(
                """
                INSERT OR REPLACE INTO comments(
                    job_id, feed_id, comment_id, parent_comment_id, level,
                    user_id, user_name, content, like_count, created_time,
                    ip_location, sentiment, intent, raw_json
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    job_id,
                    comment["feed_id"],
                    comment["comment_id"],
                    comment.get("parent_comment_id"),
                    comment["level"],
                    comment.get("user_id"),
                    comment.get("user_name"),
                    comment.get("content"),
                    comment.get("like_count", 0),
                    comment.get("created_time"),
                    comment.get("ip_location"),
                    comment.get("sentiment", "neutral"),
                    comment.get("intent", "other"),
                    json.dumps(comment.get("raw", {}), ensure_ascii=False),
                ),
            )
        conn.commit()
        conn.close()

    def list_jobs(self) -> List[Dict[str, Any]]:
        conn = self._connect()
        rows = conn.execute(
            "SELECT id, keyword, post_limit, created_at, status, error_message FROM jobs ORDER BY id DESC"
        ).fetchall()
        conn.close()
        return [dict(row) for row in rows]

    def get_job(self, job_id: int) -> Optional[Dict[str, Any]]:
        conn = self._connect()
        row = conn.execute(
            "SELECT id, keyword, post_limit, created_at, status, report_json, error_message FROM jobs WHERE id = ?",
            (job_id,),
        ).fetchone()
        if not row:
            conn.close()
            return None

        posts = conn.execute(
            "SELECT feed_id, title, author, like_count, comment_count, collect_count FROM posts WHERE job_id = ? ORDER BY id ASC",
            (job_id,),
        ).fetchall()

        comment_stats = conn.execute(
            """
            SELECT
                COUNT(*) AS total_comments,
                COALESCE(SUM(CASE WHEN level = 1 THEN 1 ELSE 0 END), 0) AS top_level_comments,
                COALESCE(SUM(CASE WHEN level = 2 THEN 1 ELSE 0 END), 0) AS sub_comments
            FROM comments WHERE job_id = ?
            """,
            (job_id,),
        ).fetchone()

        report = json.loads(row["report_json"]) if row["report_json"] else None

        conn.close()
        data = dict(row)
        data["posts"] = [dict(p) for p in posts]
        data["comment_stats"] = dict(comment_stats) if comment_stats else {}
        data["report"] = report
        data.pop("report_json", None)
        return data

    def search_comments_for_job(self, job_id: int, keyword: str, limit: int = 8) -> List[Dict[str, Any]]:
        conn = self._connect()
        pattern = f"%{keyword}%"
        rows = conn.execute(
            """
            SELECT feed_id, comment_id, content, user_name, sentiment, intent
            FROM comments
            WHERE job_id = ? AND content LIKE ?
            ORDER BY like_count DESC, id DESC
            LIMIT ?
            """,
            (job_id, pattern, limit),
        ).fetchall()
        conn.close()
        return [dict(r) for r in rows]

    def list_comments_for_job(self, job_id: int, limit: int = 5000) -> List[Dict[str, Any]]:
        conn = self._connect()
        rows = conn.execute(
            """
            SELECT feed_id, comment_id, content, user_name, like_count, sentiment, intent
            FROM comments
            WHERE job_id = ? AND content IS NOT NULL AND content != ''
            ORDER BY like_count DESC, id DESC
            LIMIT ?
            """,
            (job_id, limit),
        ).fetchall()
        conn.close()
        return [dict(r) for r in rows]

    def aggregate_intent_sentiment(self, job_id: int) -> Dict[str, Dict[str, int]]:
        conn = self._connect()

        intent_rows = conn.execute(
            "SELECT intent, COUNT(*) AS cnt FROM comments WHERE job_id = ? GROUP BY intent ORDER BY cnt DESC",
            (job_id,),
        ).fetchall()
        sentiment_rows = conn.execute(
            "SELECT sentiment, COUNT(*) AS cnt FROM comments WHERE job_id = ? GROUP BY sentiment ORDER BY cnt DESC",
            (job_id,),
        ).fetchall()

        conn.close()
        return {
            "intent": {row["intent"]: row["cnt"] for row in intent_rows},
            "sentiment": {row["sentiment"]: row["cnt"] for row in sentiment_rows},
        }

    def list_posts_raw_for_job(self, job_id: int, limit: int = 200) -> List[Dict[str, Any]]:
        conn = self._connect()
        rows = conn.execute(
            """
            SELECT title, raw_json
            FROM posts
            WHERE job_id = ?
            ORDER BY id ASC
            LIMIT ?
            """,
            (job_id, limit),
        ).fetchall()
        conn.close()

        result: List[Dict[str, Any]] = []
        for row in rows:
            raw = {}
            try:
                raw = json.loads(row["raw_json"]) if row["raw_json"] else {}
            except json.JSONDecodeError:
                raw = {}
            result.append({"title": row["title"] or "", "raw": raw})
        return result

    def list_posts_for_job(self, job_id: int) -> List[Dict[str, Any]]:
        conn = self._connect()
        rows = conn.execute(
            """
            SELECT feed_id, xsec_token, title, author, like_count, comment_count, collect_count, raw_json
            FROM posts
            WHERE job_id = ?
            ORDER BY id ASC
            """,
            (job_id,),
        ).fetchall()
        conn.close()

        result: List[Dict[str, Any]] = []
        for row in rows:
            raw = {}
            try:
                raw = json.loads(row["raw_json"]) if row["raw_json"] else {}
            except json.JSONDecodeError:
                raw = {}
            result.append(
                {
                    "feed_id": row["feed_id"],
                    "xsec_token": row["xsec_token"],
                    "title": row["title"] or "",
                    "author": row["author"] or "",
                    "like_count": row["like_count"] or 0,
                    "comment_count": row["comment_count"] or 0,
                    "collect_count": row["collect_count"] or 0,
                    "raw": raw,
                }
            )
        return result

    def list_comments_full_for_job(self, job_id: int) -> List[Dict[str, Any]]:
        conn = self._connect()
        rows = conn.execute(
            """
            SELECT
                feed_id, comment_id, parent_comment_id, level, user_id, user_name,
                content, like_count, created_time, ip_location, sentiment, intent, raw_json
            FROM comments
            WHERE job_id = ?
            ORDER BY id ASC
            """,
            (job_id,),
        ).fetchall()
        conn.close()

        result: List[Dict[str, Any]] = []
        for row in rows:
            raw = {}
            try:
                raw = json.loads(row["raw_json"]) if row["raw_json"] else {}
            except json.JSONDecodeError:
                raw = {}
            result.append(
                {
                    "feed_id": row["feed_id"],
                    "comment_id": row["comment_id"],
                    "parent_comment_id": row["parent_comment_id"],
                    "level": row["level"] or 1,
                    "user_id": row["user_id"],
                    "user_name": row["user_name"],
                    "content": row["content"] or "",
                    "like_count": row["like_count"] or 0,
                    "created_time": row["created_time"],
                    "ip_location": row["ip_location"] or "",
                    "sentiment": row["sentiment"] or "neutral",
                    "intent": row["intent"] or "other",
                    "raw": raw,
                }
            )
        return result

    def delete_job(self, job_id: int) -> bool:
        conn = self._connect()
        cur = conn.cursor()
        cur.execute("DELETE FROM comments WHERE job_id = ?", (job_id,))
        cur.execute("DELETE FROM posts WHERE job_id = ?", (job_id,))
        cur.execute("DELETE FROM jobs WHERE id = ?", (job_id,))
        deleted = cur.rowcount > 0
        conn.commit()
        conn.close()
        return deleted

    def delete_all_jobs(self) -> Dict[str, int]:
        conn = self._connect()
        cur = conn.cursor()
        comments_deleted = cur.execute("DELETE FROM comments").rowcount
        posts_deleted = cur.execute("DELETE FROM posts").rowcount
        jobs_deleted = cur.execute("DELETE FROM jobs").rowcount
        conn.commit()
        conn.close()
        return {
            "jobs_deleted": int(jobs_deleted),
            "posts_deleted": int(posts_deleted),
            "comments_deleted": int(comments_deleted),
        }
