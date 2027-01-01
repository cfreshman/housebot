"""Report lifetime of an already requested interval. No acquisition, fallback or storage."""
from datetime import datetime, timezone


def iso(t):
    return datetime.fromtimestamp(t,timezone.utc).isoformat()


def age_band(start, end, checked_at, seconds, requested):
    oldest = checked_at - seconds
    if start >= oldest:
        state = 'within-age-limit'
    elif end <= oldest:
        state = 'expired'
    else:
        state = 'beginning-expired'
    return dict(requested=bool(requested), ageStatus=state,
                lifetimeSeconds=seconds, oldestNominalTime=iso(oldest),
                fullIntervalExpiresAt=iso(start + seconds), finalSampleExpiresBy=iso(end + seconds))


def window(start, end, checked_at, *, video, audio, video_seconds, audio_seconds):
    # Report the other modality's clock budget too, without claiming any samples exist.
    return dict(requestedStartAt=iso(start), requestedEndAt=iso(end), checkedAt=iso(checked_at),
                video=age_band(start,end,checked_at,video_seconds,video),
                audio=age_band(start,end,checked_at,audio_seconds,audio),
                basis='Nominal age limits only. Sensor coverage and alignment require separate evidence.')


def failure(exc, info):
    """Allowlisted public codes only. No arbitrary exception text or media in the response."""
    if isinstance(exc,ValueError) and str(exc)=='clip window outside retained local range' and info:
        if not info['validDuration']:
            return 'clip-duration-out-of-range','The requested duration falls outside the supported clip range.'
        if info['futureEnd']:
            return 'clip-end-in-future','The requested end is later than the local sensor clock permits.'
        v, a = info['video'], info['audio']
        if v['requested'] and v['ageStatus']!='within-age-limit':
            note = ('The beginning of the requested camera interval expired.' if v['ageStatus']=='beginning-expired'
                    else 'The requested camera interval expired.')
            if a['requested'] and a['ageStatus']=='within-age-limit':
                note += (' The original interval is within the microphone age limit. '
                         'An audio-only request can check its actual coverage. No substitute was run.')
            return 'clip-camera-interval-expired',note
        if a['requested'] and a['ageStatus']!='within-age-limit':
            return 'clip-audio-interval-expired','The full microphone interval is no longer within retention.'
    if isinstance(exc,ValueError):
        if str(exc)=='unknown/duplicate source':
            return 'clip-source-unavailable','The requested camera selection is unavailable.'
        if str(exc) in ('invalid calibration error','degenerate crop','unvalidated alternate lens'):
            return 'clip-projection-unavailable','The retained lens or projected crop could not be verified.'
        if str(exc) in ('parent digest mismatch','image dimensions mismatch','empty crop','region'):
            return 'clip-crop-unavailable','The requested crop could not be verified against its parent.'
    if isinstance(exc,RuntimeError) and str(exc)=='requested local clip samples unavailable':
        return 'clip-no-samples','No usable samples were found for the selected interval.'
    return 'clip-evidence-unavailable','Requested local clip could not be acquired.'
