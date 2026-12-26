"""更新を長く確認できていないことを、知らせるかどうかの判断(core/update_staleness.py)。"""
import datetime

import pytest

from graphica.core.update_staleness import (
    CERTIFICATE, CONNECTION, CheckRecord, after_failure, after_success, days_without_success, failure_kind, parse_date,
    should_notify)

START = datetime.date(2027, 3, 1)


def day(number):
    return START + datetime.timedelta(days=number)


def notices(starts, record=None):
    """(日, 確認が成功したか) を順に起動したとして、知らせた日の一覧と最後の記録。"""
    record, shown = record or CheckRecord(), []
    for today, succeeded in starts:
        if succeeded:
            record = after_success(today)
            continue
        record = after_failure(record, today)
        if should_notify(record, today):
            shown.append(today)
            record = CheckRecord(record.counting_from, record.first_failure, today)
    return shown, record


def failing(days):
    return [(day(n), False) for n in days]


def test_without_a_record_the_count_starts_at_the_first_start():
    shown, record = notices(failing([0]))
    assert shown == [] and record.counting_from == day(0)
    assert notices(failing(range(14)))[0] == []
    assert notices(failing(range(15)))[0] == [day(14)]


def test_it_comes_back_only_after_the_same_number_of_days():
    assert notices(failing(range(45)))[0] == [day(14), day(28), day(42)]


def test_several_starts_on_one_day_show_it_once():
    assert notices(failing([0, 14, 14, 14]))[0] == [day(14)]


def test_one_success_starts_the_count_again():
    starts = failing(range(14)) + [(day(14), True)] + failing(range(15, 28))
    shown, record = notices(starts)
    assert shown == [] and record.counting_from == day(14)
    assert notices(starts + failing([28]))[0] == [day(28)]


def test_a_single_failure_after_a_long_break_is_not_enough():
    starts = [(day(0), True)] + failing([60, 60])
    assert notices(starts)[0] == []
    assert notices(starts + failing([61]))[0] == [day(61)]


# --- 時計の狂い ---

def test_records_from_a_clock_that_ran_ahead_do_not_silence_it_forever():
    far = datetime.date(2099, 1, 1)
    record = CheckRecord(counting_from=far, first_failure=far, last_notice=far)
    assert notices(failing(range(40)), record)[0] == [day(14), day(28)]


def test_a_clock_that_jumps_ahead_once_does_not_repeat_it():
    starts = failing(range(3)) + [(datetime.date(2099, 1, 1), False)] + failing(range(3, 17))
    assert notices(starts)[0] == [datetime.date(2099, 1, 1)]


def test_a_clock_that_falls_back_at_every_start_does_not_repeat_it():
    """電池の切れた PC: 起動のたびに 2000 年から始まり、しばらくして今の日付に直る。"""
    reset = datetime.date(2000, 1, 1)
    starts = [start for n in range(40) for start in ((reset, False), (day(n), False))]
    assert notices(starts)[0] == [day(14), day(28)]


def test_an_impossible_date_changes_nothing():
    record = CheckRecord(day(0), day(1), None)
    reset = datetime.date(2000, 1, 1)
    assert after_failure(record, reset) == record and not should_notify(record, reset)


def test_a_record_with_an_impossible_date_is_counted_from_today():
    record = after_failure(CheckRecord(datetime.date(1970, 1, 1), datetime.date(1970, 1, 1)), day(0))
    assert record == CheckRecord(day(0), day(0)) and not should_notify(record, day(0))


# --- 記録の読み方と理由 ---

@pytest.mark.parametrize("text", ["", None, "昨日", "2027-13-01"])
def test_a_broken_date_counts_as_no_record(text):
    assert parse_date(text) is None


def test_days_are_counted_from_the_last_success():
    assert days_without_success(CheckRecord(day(0)), day(16)) == 16
    assert days_without_success(CheckRecord(), day(16)) == 0


@pytest.mark.parametrize("message, kind", [
    ("<urlopen error [SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: certificate has expired (_ssl.c:1010)>",
     CERTIFICATE),
    ("<urlopen error [Errno 11001] getaddrinfo failed>", CONNECTION),
    ("<urlopen error timed out>", CONNECTION),
    ("The read operation timed out", CONNECTION),
    ("HTTP Error 403: rate limit exceeded", None),
    ("Expecting value: line 1 column 1 (char 0)", None),
])
def test_the_reason_is_named_only_when_it_is_known(message, kind):
    assert failure_kind(message) == kind
