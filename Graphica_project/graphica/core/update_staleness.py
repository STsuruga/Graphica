"""新しい版の確認が長く成功していないとき、利用者に知らせるかどうかの判断。日付だけで決め、画面・設定・通信に触れない。"""
import datetime
from dataclasses import dataclass, replace

NOTICE_AFTER_DAYS = 14
# この機能を作った日。これより前の日付は、PC の時計が狂っているときのもの(電池の切れた PC は起動のたびに昔の日付へ戻る)
_EARLIEST_DATE = datetime.date(2026, 12, 27)

CERTIFICATE = "certificate"
CONNECTION = "connection"


@dataclass(frozen=True)
class CheckRecord:
    counting_from: datetime.date | None = None  # 最後に成功した日。まだ無ければ、初めて失敗した日
    first_failure: datetime.date | None = None  # 最後の成功より後で、初めて失敗した日
    last_notice: datetime.date | None = None    # 最後に知らせた日


def parse_date(text: str) -> datetime.date | None:
    try:
        return datetime.date.fromisoformat(text)
    except (TypeError, ValueError):
        return None


def after_success(today: datetime.date) -> CheckRecord:
    return CheckRecord(counting_from=today)


def after_failure(record: CheckRecord, today: datetime.date) -> CheckRecord:
    """失敗を記録に入れる。未来の日付と昔すぎる日付は今日に直す(時計が進んでいた間の記録で、永久に出なくなるのを防ぐ)。"""
    if today < _EARLIEST_DATE:
        return record

    def repaired(day: datetime.date) -> datetime.date:
        return day if _EARLIEST_DATE <= day <= today else today

    return replace(record,
                   counting_from=repaired(record.counting_from or today),
                   first_failure=repaired(record.first_failure or today),
                   last_notice=None if record.last_notice is None else repaired(record.last_notice))


def days_without_success(record: CheckRecord, today: datetime.date) -> int:
    return 0 if record.counting_from is None else (today - record.counting_from).days


def should_notify(record: CheckRecord, today: datetime.date) -> bool:
    """after_failure() の後の記録で決める。別の日にも失敗していることを求める(久しぶりに開いた日の1回の失敗では出さない)。"""
    return (today >= _EARLIEST_DATE
            and record.first_failure is not None and record.first_failure < today
            and days_without_success(record, today) >= NOTICE_AFTER_DAYS
            and (record.last_notice is None or (today - record.last_notice).days >= NOTICE_AFTER_DAYS))


def failure_kind(message: str) -> str | None:
    """urllib の誤りの文から、利用者に短く伝えられる理由。分からなければ None。"""
    if "CERTIFICATE_VERIFY_FAILED" in message:
        return CERTIFICATE
    if message.startswith("<urlopen error") or "timed out" in message:
        return CONNECTION
    return None
