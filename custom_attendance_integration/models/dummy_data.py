# -*- coding: utf-8 -*-
"""Deterministic dummy biometric feed. Pure Python, no ORM access."""
from datetime import date, timedelta

# (biometric id, employee name)
DUMMY_EMPLOYEES = [
    ('BIO001', 'Rahul Sharma'),
    ('BIO002', 'Amit Kumar'),
    ('BIO003', 'Priya Patel'),
    ('BIO004', 'Sneha Iyer'),
    ('BIO005', 'Vikram Singh'),
    ('BIO006', 'Neha Gupta'),
]

# scenario -> (check_in, check_out) local wall-clock times
SCENARIOS = {
    0: ('09:00:00', '18:00:00'),   # full day
    1: ('09:05:00', '18:10:00'),   # full day
    2: ('09:45:00', '18:10:00'),   # late arrival
    3: ('09:05:00', '16:30:00'),   # early departure
    4: ('08:55:00', '17:55:00'),   # full day, early bird
    5: ('09:00:00', '18:30:00'),   # full day (incomplete on the latest workday)
}


def previous_workday(today):
    day = today - timedelta(days=1)
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return day


def _row(emp_id, name, day, check_in, check_out, source='biometric'):
    return {
        'external_employee_id': emp_id,
        'employee_name': name,
        'attendance_date': day.strftime('%Y-%m-%d'),
        'check_in': check_in,
        'check_out': check_out,
        'source': source,
    }


def build_dummy_feed(date_from, date_to, today=None, include_invalid=False):
    """Return the raw rows an external biometric API would send.

    Only past working days (strictly before ``today``) are produced. The most
    recent working day contains one open (no check-out) row per employee whose
    scenario is 5, so later runs complete it (update path).
    """
    today = today or date.today()
    last_workday = previous_workday(today)
    rows = []
    day = date_from
    last = min(date_to, today - timedelta(days=1))
    while day <= last:
        if day.weekday() < 5:
            stamp = day.strftime('%Y-%m-%d')
            for idx, (emp_id, name) in enumerate(DUMMY_EMPLOYEES):
                scenario = (day.toordinal() + idx) % 6
                t_in, t_out = SCENARIOS[scenario]
                check_out = '%s %s' % (stamp, t_out)
                if scenario == 5 and day == last_workday:
                    check_out = None
                rows.append(_row(emp_id, name, day, '%s %s' % (stamp, t_in), check_out))
        day += timedelta(days=1)

    if include_invalid and date_from <= last_workday <= date_to:
        stamp = last_workday.strftime('%Y-%m-%d')
        rows += [
            # unknown biometric id
            _row('BIO999', 'Unknown Person', last_workday, stamp + ' 09:00:00', stamp + ' 18:00:00'),
            # invalid timestamp
            _row('BIO001', 'Rahul Sharma', last_workday, 'not-a-date', stamp + ' 18:00:00'),
            # check-out before check-in
            _row('BIO002', 'Amit Kumar', last_workday, stamp + ' 18:00:00', stamp + ' 09:00:00'),
            # missing employee id
            _row('', '', last_workday, stamp + ' 09:00:00', stamp + ' 18:00:00'),
            # unsupported source
            _row('BIO003', 'Priya Patel', last_workday, stamp + ' 09:00:00', stamp + ' 18:00:00', source='fax'),
        ]
        if rows:
            rows.append(dict(rows[0]))  # exact duplicate row inside the same feed
    return rows
