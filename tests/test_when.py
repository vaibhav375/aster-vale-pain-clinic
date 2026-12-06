import pytest

from labeler.when import day_offset, is_this_week_only, iso, resolve_when, to_ist
from tests.factories import W

M = "2026-11-09T14:00:00+05:30"

CASES = [
 (M, dict(day_ref="tomorrow", hour=4), "2026-11-10T16:00:00+05:30"),            # 1 EX1, F5 1–7 = PM
 (M, dict(day_ref="tomorrow"), "2026-11-10T11:00:00+05:30"),                     # 2 day, no time
 (M, dict(day_ref="day_after"), "2026-11-11T11:00:00+05:30"),                    # 3 parso
 (M, dict(relative_amount=3, relative_unit="days"), "2026-11-12T11:00:00+05:30"),# 4
 (M, dict(relative_amount=2, relative_unit="hours"), "2026-11-09T16:00:00+05:30"),# 5
 (M, dict(weekday="wed"), "2026-11-11T11:00:00+05:30"),                          # 6 strictly future
 (M, dict(weekday="mon"), "2026-11-16T11:00:00+05:30"),                          # 7 today excluded
 (M, dict(weekday="mon", week_qualifier="this", hour=4), "2026-11-09T16:00:00+05:30"),  # 8
 (M, dict(weekday="mon", week_qualifier="this", hour=10), "2026-11-16T10:00:00+05:30"), # 9 today's 10:00 is past
 (M, dict(weekday="wed", week_qualifier="next"), "2026-11-18T11:00:00+05:30"),   # 10 following Mon–Sun week
 (M, dict(week_qualifier="next"), "2026-11-16T11:00:00+05:30"),                  # 11 next week alone
 (M, dict(week_qualifier="this"), None),                                         # 12 this week alone = vague
 (M, dict(hour=4), "2026-11-09T16:00:00+05:30"),                                 # 13 time only, future
 (M, dict(hour=10), "2026-11-10T10:00:00+05:30"),                                # 14 time only, past -> tomorrow
 (M, dict(hour=12), "2026-11-10T12:00:00+05:30"),                                # 15 noon, past -> tomorrow
 (M, dict(day_ref="tomorrow", part_of_day="morning"), "2026-11-10T10:00:00+05:30"),   # 16
 (M, dict(day_ref="today", part_of_day="evening"), "2026-11-09T18:00:00+05:30"),      # 17
 (M, dict(day_ref="tomorrow", part_of_day="lunch"), "2026-11-10T13:00:00+05:30"),     # 18
 (M, dict(day_ref="tomorrow", part_of_day="afternoon"), "2026-11-10T15:00:00+05:30"), # 19
 (M, dict(day_ref="tomorrow", hour=9, am_pm="pm"), "2026-11-10T21:00:00+05:30"),      # 20 explicit wins
 (M, dict(day_ref="tomorrow", hour=7, part_of_day="morning"), "2026-11-10T07:00:00+05:30"),  # 21
 (M, dict(day_ref="today", hour=10), None),                                      # 22 past same-day time rejected
 (M, dict(day_ref="next_month"), "2026-12-01T11:00:00+05:30"),                   # 23 F11
 (M, dict(relative_amount=1, relative_unit="months"), "2026-12-09T11:00:00+05:30"),   # 24 F11
 (M, dict(day_of_month=9), None),                                                # 25 F6: today's date, 11:00 passed -> rejected
 (M, dict(day_of_month=9, month=11, hour=10), None),                             # 25b F6: past same-day time, month given
 (M, dict(day_of_month=9, hour=4), "2026-11-09T16:00:00+05:30"),                 # 25c today's date, future time
 (M, dict(day_of_month=20), "2026-11-20T11:00:00+05:30"),                        # 26
 (M, dict(relative_amount=1, relative_unit="weeks"), "2026-11-16T11:00:00+05:30"),    # 27
 (M, dict(), None),                                                              # 28
 ("2026-01-31T10:00:00+05:30", dict(relative_amount=1, relative_unit="months"), "2026-02-28T11:00:00+05:30"),  # 29 clamp
 ("2026-12-30T15:00:00+05:30", dict(day_ref="day_after"), "2027-01-01T11:00:00+05:30"),  # 30 year boundary
 ("2026-12-28T15:00:00+05:30", dict(day_of_month=2), "2027-01-02T11:00:00+05:30"),       # 31
 ("2026-10-17T18:05:01+05:30", dict(day_of_month=4, month=11), "2026-11-04T11:00:00+05:30"),      # 32 AVT-029
 ("2026-10-15T14:11:01+05:30", dict(relative_amount=15, relative_unit="minutes"), "2026-10-15T14:26:01+05:30"),  # 33 AVT-047
 ("2026-10-17T12:49:44+05:30", dict(weekday="wed"), "2026-10-21T11:00:00+05:30"),        # 34 AVT-026
 ("2026-10-17T12:36:14+05:30", dict(week_qualifier="next"), "2026-10-19T11:00:00+05:30"), # 35 AVT-040
 ("2026-10-15T10:39:36+05:30", dict(day_ref="today", part_of_day="evening"), "2026-10-15T18:00:00+05:30"),  # 36 AVT-044
 ("2026-10-14T13:19:21+05:30", dict(day_ref="tomorrow", part_of_day="evening"), "2026-10-15T18:00:00+05:30"),  # 37 AVT-004
 ("2026-10-15T18:28:03+05:30", dict(day_of_month=26), "2026-10-26T11:00:00+05:30"),      # 38 AVT-017
 ("2026-11-09T08:30:00Z", dict(day_ref="tomorrow", hour=4), "2026-11-10T16:00:00+05:30"),  # 39 UTC input
 ("2026-10-15T18:28:03+05:30", dict(weekday="mon", day_of_month=26, month=10), "2026-10-26T11:00:00+05:30"),  # 40 AVT-017 final run: the date beats a derived weekday
 ("2026-10-15T18:28:03+05:30", dict(week_qualifier="next", day_of_month=26), "2026-10-26T11:00:00+05:30"),       # 41 "next week, on the 26th"
 ("2026-10-16T12:49:09+05:30", dict(weekday="wed", day_of_month=21, month=10), "2026-10-21T11:00:00+05:30"),     # 42 AVT-049
]


@pytest.mark.parametrize("start,kw,expected", CASES)
def test_resolve_when(start, kw, expected):
    t = resolve_when(W(**kw), to_ist(start))
    assert (iso(t) if t else None) == expected


def test_is_this_week_only():
    assert is_this_week_only(W(week_qualifier="this"))
    assert not is_this_week_only(W(week_qualifier="this", weekday="fri"))
    assert not is_this_week_only(W(week_qualifier="next"))


def test_day_offset_counts_ist_calendar_days():
    start = to_ist("2026-11-09T23:30:00+05:30")
    assert day_offset(to_ist("2026-11-10T00:10:00+05:30"), start) == 1
    assert day_offset(to_ist("2026-11-09T18:00:00Z"), start) == 0  # 23:30 IST, same day


def test_naive_timestamp_is_read_as_ist(monkeypatch):   # review: it followed the host timezone
    import time
    monkeypatch.setenv("TZ", "America/New_York")
    time.tzset()
    try:
        assert iso(to_ist("2026-12-05T10:00:00")) == "2026-12-05T10:00:00+05:30"
    finally:
        monkeypatch.undo()
        time.tzset()
