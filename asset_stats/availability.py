"""Indicator availability is separate from eligibility of an individual source row."""


def trailing_count(values):
    count = 0
    for value in reversed(values):
        if value is None:
            break
        count += 1
    return count


def available(value, required, available_samples, day, *, latest_valid=True, reset=False, sample_unit='source_observations'):
    reason = None
    if not latest_valid:
        reason = 'latest_input_missing_or_invalid'
    elif value is None:
        reason = 'insufficient_warmup' if reset else 'insufficient_history'
    return dict(value=value, status='available' if value is not None and latest_valid else 'unavailable',
                observation_date=day, samples_required=required, samples_available=available_samples,
                sample_unit=sample_unit, reason=reason,
                reason_codes=([reason]+(['invalid_input_in_window'] if reset else [])) if reason else [],
                scope='latest_source_observation', sampling='source_observations; not an assertion of complete market-session coverage')
