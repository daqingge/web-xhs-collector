import json
import os
import re
import signal
import socket
import socketserver
import subprocess
import sys
import time
from collections import Counter, defaultdict
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, urlparse

from ai_assistant import AIAssistant
from collector import XHSCollectorService
from storage import Storage


BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
DATA_DIR = BASE_DIR / "data"
DB_PATH = str(DATA_DIR / "xhs_collector.db")

MCP_URL = os.getenv("XHS_MCP_URL", "http://127.0.0.1:18060/mcp")
PORT = int(os.getenv("PORT", "8765"))
MCP_HOST = "127.0.0.1"
MCP_PORT = 18060

# MCP Server 进程
_mcp_process: Optional[subprocess.Popen] = None


def _check_mcp_available() -> bool:
    """检查 MCP server 是否可用"""
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(2)
        result = sock.connect_ex((MCP_HOST, MCP_PORT))
        sock.close()
        return result == 0
    except Exception:
        return False


def _wait_for_mcp(timeout: int = 30) -> bool:
    """等待 MCP server 就绪"""
    start = time.time()
    while time.time() - start < timeout:
        if _check_mcp_available():
            return True
        time.sleep(0.5)
    return False


def _start_mcp_server() -> bool:
    """启动 MCP server，返回是否成功启动（新进程）"""
    global _mcp_process

    # 检查是否已经运行
    if _check_mcp_available():
        print(f"[MCP] 已运行在 {MCP_HOST}:{MCP_PORT}")
        return True

    # 检查是否有已有进程（可能是手动启动的）
    print("[MCP] 未检测到运行中的 MCP server")

    # 尝试通过 npx 启动
    mcp_script = BASE_DIR / "mcp_server.js"

    if not mcp_script.exists():
        print("[MCP] 错误: 找不到 mcp_server.js")
        return False

    print("[MCP] 正在启动 xiaohongshu-mcp-server...")
    try:
        _mcp_process = subprocess.Popen(
            [sys.executable, str(mcp_script)],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )
        # 等待 MCP server 就绪
        if _wait_for_mcp():
            print("[MCP] 启动成功！")
            return True
        else:
            print("[MCP] 警告: 启动超时，但继续运行...")
            return True  # 仍继续运行，让后续调用处理
    except FileNotFoundError:
        print("[MCP] 错误: 找不到 Python 解释器")
        return False
    except Exception as exc:
        print(f"[MCP] 启动失败: {exc}")
        return False


def _stop_mcp_server():
    """停止 MCP server 进程"""
    global _mcp_process
    if _mcp_process is not None:
        try:
            _mcp_process.terminate()
            _mcp_process.wait(timeout=5)
            print("[MCP] 已停止")
        except Exception:
            _mcp_process.kill()
            print("[MCP] 已强制停止")
        _mcp_process = None

storage = Storage(DB_PATH)
ai_assistant = AIAssistant()
collector = XHSCollectorService(MCP_URL, storage, ai_assistant=ai_assistant)

SHOP_SUFFIXES = (
    "火锅",
    "火锅店",
    "老火锅",
    "串串",
    "烤肉",
    "烧烤",
    "餐厅",
    "饭店",
    "小馆",
    "酒馆",
    "店",
)
QUESTION_HINTS_SHOP = ("哪家", "店", "店名", "品牌", "门店", "推荐店", "提到最多")
SHOP_PREFIX_NOISE = (
    "我更喜欢",
    "我最喜欢",
    "我喜欢",
    "我觉得",
    "感觉",
    "觉得",
    "推荐",
    "另外",
    "还有",
    "比如",
    "像",
    "这家",
    "那家",
    "我们",
    "大家",
)
SHOP_NOISE_PARTS = (
    "好吃吗",
    "不好吃",
    "还不错",
    "没人说",
    "附近的",
    "正在",
    "挑",
    "从小到大",
    "我朋友",
    "个人觉得",
)


def _read_json(handler: SimpleHTTPRequestHandler) -> Dict[str, Any]:
    length = int(handler.headers.get("Content-Length", "0"))
    raw = handler.rfile.read(length).decode("utf-8") if length else "{}"
    return json.loads(raw or "{}")


def _is_shop_question(question: str) -> bool:
    return any(token in question for token in QUESTION_HINTS_SHOP)


def _normalize_shop_name(name: str) -> str:
    cleaned = re.sub(r"[\s\.,，。!！?？:：;；\(\)（）\[\]【】]+", "", name)
    while True:
        changed = False
        for prefix in SHOP_PREFIX_NOISE:
            if cleaned.startswith(prefix) and len(cleaned) > len(prefix) + 1:
                cleaned = cleaned[len(prefix) :]
                changed = True
        if not changed:
            break
    cleaned = cleaned.strip("的这那家")
    return cleaned


def _extract_shop_mentions(text: str) -> List[str]:
    if not text:
        return []

    mentions: List[str] = []
    # Match potential shop names, e.g. "赵美丽火锅" / "XX店".
    chunks = re.split(r"[，,。.!！？?、\s]+", text)
    for chunk in chunks:
        if not chunk:
            continue
        sub_chunks = re.split(r"[和及跟与]", chunk)
        for sub in sub_chunks:
            if not sub:
                continue
            for suffix in SHOP_SUFFIXES:
                pattern = rf"([\u4e00-\u9fffA-Za-z0-9]{{2,14}}{suffix})"
                for match in re.findall(pattern, sub):
                    name = _normalize_shop_name(match)
                    if len(name) < 2:
                        continue
                    if any(part in name for part in SHOP_NOISE_PARTS):
                        continue
                    if name in ("火锅", "火锅店", "老火锅", "店"):
                        continue
                    mentions.append(name)
    return mentions


def _extract_shop_candidates_from_posts(job_id: int) -> List[str]:
    posts = storage.list_posts_raw_for_job(job_id, limit=200)
    candidates: Counter[str] = Counter()
    for post in posts:
        title = post.get("title", "")
        raw = post.get("raw", {})
        desc = (
            raw.get("data", {})
            .get("note", {})
            .get("desc", "")
        )
        for source_text in (title, desc):
            for name in _extract_shop_mentions(source_text):
                if 2 <= len(name) <= 14:
                    candidates[name] += 1
    # Keep frequently seen names first; if all are unique still keep a reasonable set.
    return [name for name, _ in candidates.most_common(80)]


class AppHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(STATIC_DIR), **kwargs)

    def _json(self, data: Dict[str, Any], status: int = HTTPStatus.OK) -> None:
        payload = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)

        if parsed.path == "/api/jobs":
            self._json({"jobs": storage.list_jobs()})
            return

        if parsed.path == "/api/config":
            self._json(
                {
                    "ai_enabled": ai_assistant.enabled,
                    "ai_model": ai_assistant.model if ai_assistant.enabled else None,
                    "ai_provider": ai_assistant.provider if ai_assistant.enabled else None,
                }
            )
            return

        if parsed.path.startswith("/api/jobs/"):
            parts = parsed.path.strip("/").split("/")
            if len(parts) >= 3 and parts[0] == "api" and parts[1] == "jobs":
                try:
                    job_id = int(parts[2])
                except ValueError:
                    self._json({"error": "invalid_job_id"}, status=HTTPStatus.BAD_REQUEST)
                    return

                if len(parts) == 3:
                    job = storage.get_job(job_id)
                    if not job:
                        self._json({"error": "job_not_found"}, status=HTTPStatus.NOT_FOUND)
                        return
                    self._json(job)
                    return

                if len(parts) == 4 and parts[3] == "ask":
                    query = parse_qs(parsed.query)
                    question = (query.get("q") or [""])[0].strip()
                    if not question:
                        self._json({"error": "question_required"}, status=HTTPStatus.BAD_REQUEST)
                        return

                    answer = self._answer_question(job_id, question)
                    self._json(answer)
                    return

        super().do_GET()

    def do_POST(self) -> None:  # noqa: N802
        if self.path == "/api/collect":
            try:
                body = _read_json(self)
                keyword = str(body.get("keyword", "")).strip()
                post_limit = int(body.get("post_limit", 20))
                if not keyword:
                    self._json({"error": "keyword_required"}, status=HTTPStatus.BAD_REQUEST)
                    return
                if post_limit <= 0 or post_limit > 50:
                    self._json({"error": "post_limit_must_between_1_50"}, status=HTTPStatus.BAD_REQUEST)
                    return

                result = collector.collect(keyword=keyword, post_limit=post_limit)
                self._json(result)
            except Exception as exc:  # noqa: BLE001
                self._json({"error": str(exc)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)
            return

        self._json({"error": "not_found"}, status=HTTPStatus.NOT_FOUND)

    def do_DELETE(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)

        if parsed.path == "/api/jobs":
            result = storage.delete_all_jobs()
            self._json({"ok": True, **result})
            return

        if parsed.path.startswith("/api/jobs/"):
            parts = parsed.path.strip("/").split("/")
            if len(parts) == 3 and parts[0] == "api" and parts[1] == "jobs":
                try:
                    job_id = int(parts[2])
                except ValueError:
                    self._json({"error": "invalid_job_id"}, status=HTTPStatus.BAD_REQUEST)
                    return

                deleted = storage.delete_job(job_id)
                if not deleted:
                    self._json({"error": "job_not_found"}, status=HTTPStatus.NOT_FOUND)
                    return
                self._json({"ok": True, "job_id": job_id})
                return

        self._json({"error": "not_found"}, status=HTTPStatus.NOT_FOUND)

    def _answer_question(self, job_id: int, question: str) -> Dict[str, Any]:
        job = storage.get_job(job_id)
        if not job:
            return {"question": question, "answer": "任务不存在", "matched": []}

        stats = storage.aggregate_intent_sentiment(job_id)
        matched = storage.search_comments_for_job(job_id, question, limit=6)

        intent_top = sorted(stats.get("intent", {}).items(), key=lambda x: x[1], reverse=True)
        sentiment_top = sorted(stats.get("sentiment", {}).items(), key=lambda x: x[1], reverse=True)

        lines = []
        if intent_top:
            lines.append("评论意图分布（Top3）: " + "，".join([f"{k}:{v}" for k, v in intent_top[:3]]))
        if sentiment_top:
            lines.append("情绪分布: " + "，".join([f"{k}:{v}" for k, v in sentiment_top]))

        if _is_shop_question(question):
            comments = storage.list_comments_for_job(job_id, limit=8000)
            mention_counter: Counter[str] = Counter()
            mention_examples: Dict[str, List[str]] = defaultdict(list)
            candidate_shops = _extract_shop_candidates_from_posts(job_id)

            for item in comments:
                content = item.get("content", "")
                if not content:
                    continue

                names = []
                if candidate_shops:
                    for shop_name in candidate_shops:
                        if shop_name in content:
                            names.append(shop_name)
                else:
                    names = _extract_shop_mentions(content)

                for name in names:
                    mention_counter[name] += 1
                    if len(mention_examples[name]) < 2:
                        mention_examples[name].append(content[:80])

            top_shops = mention_counter.most_common(6)
            if top_shops:
                lines.append("提及最多的店名（Top6）:")
                for idx, (name, cnt) in enumerate(top_shops, start=1):
                    lines.append(f"{idx}. {name}（{cnt}次）")
                    for sample in mention_examples[name]:
                        lines.append(f"   - 例: {sample}")
            else:
                lines.append("没有从评论中提取到明确店名，建议扩大帖子样本或使用“推荐哪家火锅店”这类问法。")

        if matched:
            lines.append("与问题匹配的评论示例:")
            for item in matched[:4]:
                lines.append(f"- {item.get('content', '')[:60]}")
        elif not _is_shop_question(question):
            lines.append("暂未找到直接匹配评论，建议换一个更具体的问题词（如 价格/排队/服务/口味）。")

        fallback_answer = "\n".join(lines)

        if ai_assistant.enabled:
            try:
                comment_samples = storage.list_comments_for_job(job_id, limit=120)
                ai_context = {
                    "job": {
                        "id": job.get("id"),
                        "keyword": job.get("keyword"),
                        "status": job.get("status"),
                    },
                    "report": job.get("report", {}),
                    "stats": stats,
                    "matched_comments": matched,
                    "comment_samples": [
                        {
                            "content": c.get("content", "")[:140],
                            "sentiment": c.get("sentiment"),
                            "intent": c.get("intent"),
                            "like_count": c.get("like_count", 0),
                        }
                        for c in comment_samples
                    ],
                    "rule_based_answer": fallback_answer,
                }
                ai_answer = ai_assistant.answer_question_with_ai(question=question, context=ai_context)
                return {
                    "question": question,
                    "answer": ai_answer,
                    "matched": matched,
                    "answer_mode": f"ai_{ai_assistant.provider}",
                }
            except Exception as exc:  # noqa: BLE001
                return {
                    "question": question,
                    "answer": fallback_answer + f"\n\n[AI降级] {exc}",
                    "matched": matched,
                    "answer_mode": "rule_with_ai_error",
                }

        return {
            "question": question,
            "answer": fallback_answer,
            "matched": matched,
            "answer_mode": "rule",
        }


def _cleanup(signum, frame):
    """清理函数，退出时停止 MCP server"""
    _stop_mcp_server()
    sys.exit(0)


def run() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    # 启动 MCP server
    if not _start_mcp_server():
        print("警告: 无法启动 MCP server，采集功能可能不可用")

    # 注册信号处理
    signal.signal(signal.SIGINT, _cleanup)
    signal.signal(signal.SIGTERM, _cleanup)

    socketserver.TCPServer.allow_reuse_address = True
    server = ThreadingHTTPServer(("0.0.0.0", PORT), AppHandler)
    print(f"Server running at http://127.0.0.1:{PORT}")
    print("按 Ctrl+C 停止服务")
    server.serve_forever()


if __name__ == "__main__":
    run()
