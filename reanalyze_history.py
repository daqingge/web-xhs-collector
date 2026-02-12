import json
import os
from typing import Any, Dict, List

from ai_assistant import AIAssistant
from analytics import build_report
from storage import Storage


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "data", "xhs_collector.db")


def _load_existing_report(storage: Storage, job_id: int) -> Dict[str, Any]:
    job = storage.get_job(job_id)
    if not job:
        return {}
    return job.get("report") or {}


def _list_target_jobs(storage: Storage) -> List[int]:
    job_ids: List[int] = []
    for row in storage.list_jobs():
        job_id = int(row["id"])
        posts = storage.list_posts_for_job(job_id)
        comments = storage.list_comments_full_for_job(job_id)
        if posts and comments:
            job_ids.append(job_id)
    return sorted(job_ids)


def main() -> None:
    storage = Storage(DB_PATH)
    ai = AIAssistant()
    target_job_ids = _list_target_jobs(storage)

    if not target_job_ids:
        print("No historical jobs with data found.")
        return

    print(f"AI provider: {ai.provider}, enabled={ai.enabled}, model={ai.model}")
    print(f"Reanalyzing jobs: {target_job_ids}")

    for job_id in target_job_ids:
        job = storage.get_job(job_id)
        if not job:
            continue

        keyword = job.get("keyword", "")
        posts = storage.list_posts_for_job(job_id)
        comments = storage.list_comments_full_for_job(job_id)
        existing_report = _load_existing_report(storage, job_id)

        report = build_report(keyword=keyword, posts=posts, comments=comments)
        report["job_id"] = job_id
        report["ai_enabled"] = ai.enabled
        if "skipped_inaccessible_feeds" in existing_report:
            report["skipped_inaccessible_feeds"] = existing_report.get("skipped_inaccessible_feeds", [])

        if ai.enabled:
            try:
                ai_section = ai.build_report_enhancement(
                    keyword=keyword,
                    base_report=report,
                    posts=posts,
                    comments=comments,
                )
                report.update(ai_section)
                report.pop("ai_error", None)
            except Exception as exc:  # noqa: BLE001
                report["ai_error"] = str(exc)
        else:
            report.pop("ai_error", None)

        storage.mark_job_done(job_id, report)
        print(f"Job {job_id}: updated. top_keywords={json.dumps(report.get('top_keywords', [])[:6], ensure_ascii=False)}")

    print("Done.")


if __name__ == "__main__":
    main()
