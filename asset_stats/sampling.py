"""Observation-interval checks, without inventing returns for missing sessions."""
from datetime import date, timedelta


def calendar_for(annualization, explicit=None):
    if explicit:
        return explicit
    return dict(id='calendar_days' if annualization == 365 else 'unverified_provider_sessions',
                verification='declared_daily_observation_schedule' if annualization == 365 else 'unverified',
                version='1', source_url=None)


def pair_sampling(previous, current, calendar=None):
    calendar = calendar or dict(id='unverified_provider_sessions',verification='unverified')
    gap = (current - previous).days
    kind = calendar.get('id')
    missing = None
    reason = 'calendar_unverified_gap'
    if gap <= 0:
        reason = 'non_increasing_observation_date'
    elif kind == 'calendar_days':
        if calendar.get('coverage_start') and not (calendar['coverage_start']<=previous.isoformat()<current.isoformat()<=calendar['coverage_end']):
            reason='outside_verified_calendar_coverage'
        else:
            missing = gap - 1
            reason = 'consecutive_calendar_days' if gap == 1 else 'missing_expected_calendar_days'
    elif kind == 'explicit_sessions' and calendar.get('verification') == 'verified':
        start = date.fromisoformat(calendar['coverage_start'])
        end = date.fromisoformat(calendar['coverage_end'])
        sessions = set(calendar['sessions'])
        if start <= previous < current <= end and previous.isoformat() in sessions and current.isoformat() in sessions:
            missing = sum(previous.isoformat() < day < current.isoformat() for day in sessions)
            reason = 'consecutive_verified_sessions' if missing == 0 else 'missing_expected_sessions'
        else:
            reason = 'outside_verified_calendar_coverage'
    return dict(eligible_for_daily_annualization=missing == 0 and gap > 0,
                reason=reason, gap_calendar_days=gap, missing_expected_sessions=missing,
                calendar_id=kind, calendar_verification=calendar.get('verification','unverified'))
