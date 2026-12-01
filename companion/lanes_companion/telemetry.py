"""Read an iRacing .ibt telemetry file and turn it into laps, corners and one coaching focus.

Needs numpy (`pip install 'lanes-companion[racing]'`). Nothing in the file leaves this computer
except the short summary that summary() builds: lap times, where time is lost, and one thing
to work on.
"""
from __future__ import annotations

import mmap
import re
import struct

import numpy as np

VTYPE = {0: 'S1', 1: '?', 2: '<i4', 3: '<u4', 4: '<f4', 5: '<f8'}
WANT = ['SessionTime', 'SessionNum', 'Lap', 'LapDistPct', 'LapLastLapTime', 'Speed', 'Throttle',
        'Brake', 'SteeringWheelAngle', 'Gear', 'RPM', 'Lat', 'Lon', 'LatAccel', 'LongAccel',
        'PlayerTrackSurface', 'OnPitRoad', 'IsOnTrack', 'PlayerCarMyIncidentCount']
STEP = 2.0            # metres between resampled points
OFF_TRACK, ON_TRACK = 0, 3
MIN_CLEAN, MIN_LOSS = 5, 0.15   # clean laps and seconds per lap before a focus is worth passing on


def _field(text: str, name: str) -> str | None:
    m = re.search(rf"^\s+{name}:[ \t]*(.*)$", text, re.M)
    return m.group(1).strip() or None if m else None


def _session_info(text: str) -> dict:
    """The few header fields the analysis needs, read straight from the file's YAML block."""
    def section(name: str) -> str:
        m = re.search(rf"^{name}:\n(.*?)(?=^\w|\Z)", text, re.M | re.S)
        return m.group(1) if m else ""
    weekend, drivers = section("WeekendInfo"), section("DriverInfo")
    info = {"WeekendInfo": {k: _field(weekend, k) for k in ("TrackName", "TrackID", "TrackLength", "TrackDisplayName",
                                                           "TrackConfigName", "SubSessionID", "EventType")}}
    me = _field(drivers, "DriverCarIdx")
    car = re.search(rf"^ - CarIdx: {re.escape(me)}\n(?:   .*\n)*?   CarScreenName:[ \t]*(.*)$", drivers, re.M) if me else None
    info["car"] = car.group(1).strip() if car else None
    info["sessions"] = {int(n): t.strip() for n, t in
                        re.findall(r"^ - SessionNum: (\d+)\n(?:   .*\n)*?   SessionType:[ \t]*(.*)$", section("SessionInfo"), re.M)}
    return info


def read(path):
    """Return (channels dict of numpy arrays, info dict)."""
    with open(path, 'rb') as f:
        mm = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
    (ver, status, tick, _siu, si_len, si_off, nvars, vh_off, nbuf, buf_len) = struct.unpack_from('<10i', mm, 0)
    buf_off = struct.unpack_from('<i', mm, 52)[0]
    start_date, t0, t1, lap_count, nrec = struct.unpack_from('<Qddii', mm, 112)
    names, formats, offsets = [], [], []
    have = {}
    for i in range(nvars):
        vt, off, cnt = struct.unpack_from('<iii', mm, vh_off + i * 144)
        name = mm[vh_off + i * 144 + 16: vh_off + i * 144 + 48].split(b'\0')[0].decode()
        have[name] = (vt, off, cnt)
    for n in WANT:
        if n in have and have[n][2] == 1:
            vt, off, _ = have[n]
            names.append(n); formats.append(VTYPE[vt]); offsets.append(off)
    dt = np.dtype({'names': names, 'formats': formats, 'offsets': offsets, 'itemsize': buf_len})
    nrec = min(nrec, (len(mm) - buf_off) // buf_len)
    rec = np.frombuffer(mm, dtype=dt, count=nrec, offset=buf_off)
    ch = {n: np.array(rec[n]) for n in names}
    info = _session_info(mm[si_off:si_off + si_len].split(b'\0')[0].decode('latin-1'))
    info['tick_rate'] = tick
    info['start_epoch'] = start_date
    return ch, info


def _track_len_m(info, ch):
    s = str((info.get('WeekendInfo') or {}).get('TrackLength', '')).split()
    if s:
        try:
            v = float(s[0])
            return v * 1609.344 if len(s) > 1 and s[1].startswith('mi') else v * 1000
        except ValueError:
            pass
    return None


def session_meta(info):
    w = info.get('WeekendInfo') or {}
    return {
        'track': w.get('TrackDisplayName') or w.get('TrackName'),
        'track_config': w.get('TrackConfigName'),
        'track_id': int(w.get('TrackID') or 0) or None,
        'subsession_id': int(w.get('SubSessionID') or 0),
        'event_type': w.get('EventType'),
        'car': info.get('car'),
        'sessions': info.get('sessions') or {},
    }


def split_laps(ch, info):
    """One dict per lap the player drove, with timing and a verdict (clean/off/incident/pit/partial/start)."""
    L = _track_len_m(info, ch)
    lap, pct, t, sn = ch['Lap'], ch['LapDistPct'], ch['SessionTime'], ch['SessionNum']
    ontrack = ch.get('IsOnTrack', np.ones_like(lap, bool)).astype(bool)
    pit = ch.get('OnPitRoad', np.zeros_like(lap, bool)).astype(bool)
    surf = ch.get('PlayerTrackSurface')
    inc = ch.get('PlayerCarMyIncidentCount')
    last = ch.get('LapLastLapTime')
    sessions = session_meta(info)['sessions']
    out = []
    key = sn.astype(np.int64) * 100000 + lap.astype(np.int64)
    bounds = np.flatnonzero(np.diff(key)) + 1
    starts = np.r_[0, bounds]; ends = np.r_[bounds, len(key)]
    race_first = {}
    for a, b in zip(starts, ends):
        m = np.arange(a, b)[ontrack[a:b]]
        if len(m) < 30:
            continue
        s_num, l_num = int(sn[a]), int(lap[a])
        stype = sessions.get(s_num, '')
        p = pct[m]
        full = p[0] < 0.03 and p[-1] > 0.97 and np.all(np.diff(t[m]) < 0.5) and np.all(np.diff(p) > -0.2)
        # lap time from the line crossings, interpolated between ticks (iRacing's LapLastLapTime
        # lags and is not updated for every lap, so it is only a fallback)
        lt = None
        if full and a > 0 and b < len(key) and int(sn[a - 1]) == s_num and int(sn[b]) == s_num:
            def cross(i):  # time when pct wrapped between tick i-1 and i
                p0, p1 = pct[i - 1] - 1.0, pct[i]
                f = (0 - p0) / (p1 - p0) if p1 != p0 else 0
                return t[i - 1] + f * (t[i] - t[i - 1])
            lt = float(cross(b) - cross(a))
        elif full:
            lt = float(t[m[-1]] - t[m[0]])
        v = 'clean'
        if pit[m].any():
            v = 'pit'
        elif not full:
            v = 'partial'
        elif inc is not None and inc[m[-1]] > inc[m[0]]:
            v = 'incident'
        elif surf is not None and (surf[m] == OFF_TRACK).any():
            v = 'off'
        if 'Race' in str(stype) and v in ('clean', 'off', 'incident'):
            if s_num not in race_first:
                race_first[s_num] = l_num
                v = 'start' if v == 'clean' else v
        out.append({'session_num': s_num, 'session_type': stype, 'lap': l_num, 'idx': (int(a), int(b)),
                    'lap_time': round(lt, 3) if lt else None, 'verdict': v,
                    'incidents': int(inc[m[-1]] - inc[m[0]]) if inc is not None else None,
                    'off_track_d': [round(float(x) * L) for x in _off_points(p, surf[m] if surf is not None else None)] if L else []})
    return out, L


def _off_points(p, surf):
    if surf is None:
        return []
    off = surf == OFF_TRACK
    if not off.any():
        return []
    starts = np.flatnonzero(off & ~np.r_[False, off[:-1]])
    return [p[i] for i in starts]


def resample(ch, lp, L):
    """Lap channels on a fixed distance grid (STEP metres), with elapsed time t(d)."""
    a, b = lp['idx']
    lo, hi = max(a - 3, 0), min(b + 3, len(ch['Lap']))
    idx = np.arange(lo, hi)
    x = ch['LapDistPct'][idx].astype(float)
    x = np.where(idx < a, x - 1, np.where(idx >= b, x + 1, x)) * L
    x = np.maximum.accumulate(x)
    keep = np.r_[True, np.diff(x) > 1e-6]
    idx, x = idx[keep], x[keep]
    grid = np.arange(0, L, STEP)
    r = {'d': grid}
    t = ch['SessionTime'][idx].astype(float)
    r['t'] = np.interp(grid, x, t) - np.interp(0, x, t)
    for k, n in (('v', 'Speed'), ('thr', 'Throttle'), ('brk', 'Brake'), ('steer', 'SteeringWheelAngle'),
                 ('lat', 'Lat'), ('lon', 'Lon'), ('glat', 'LatAccel')):
        if n in ch:
            r[k] = np.interp(grid, x, ch[n][idx].astype(float))
    if 'Gear' in ch:  # gears are steps, never interpolate them
        r['gear'] = ch['Gear'][idx][np.clip(np.searchsorted(x, grid), 0, len(idx) - 1)].astype(int)
    r['v'] = r['v'] * 3.6
    return r


def _smooth(y, n):
    k = np.ones(n) / n
    return np.convolve(np.r_[y[-n:], y, y[:n]], k, mode='same')[n:-n]


def find_corners(ref, min_drop=4.0):
    """Corner apexes = prominent speed minima on the reference lap; segments run max-to-max."""
    v = _smooth(ref['v'], 9)
    w = int(60 / STEP)
    n = len(v)
    cand = [i for i in range(n) if v[i] == v[max(0, i - w): i + w + 1].min()]
    # dedupe flat bottoms
    cand = [c for j, c in enumerate(cand) if j == 0 or c - cand[j - 1] > 3]
    changed = True
    while changed and cand:
        changed = False
        prom = []
        for j, c in enumerate(cand):
            left = v[(cand[j - 1] if j else 0): c + 1].max()
            right = v[c: (cand[j + 1] if j + 1 < len(cand) else n)].max()
            prom.append(min(left, right) - v[c])
        worst = int(np.argmin(prom))
        if prom[worst] < min_drop:
            cand.pop(worst); changed = True
    # a speed dip only counts as a corner if the driver did something there: brake, lift, or real lateral g
    def acted(c):
        lo, hi = max(0, c - w * 2), min(n, c + w // 2)
        return (ref['brk'][lo:hi].max() > 0.05 or ref['thr'][lo:hi].min() < 0.7
                or ('glat' in ref and np.abs(ref['glat'][lo:hi]).max() > 9))
    cand = [c for c in cand if acted(c)]
    bounds = [0] + [int(cand[j] + np.argmax(v[cand[j]: cand[j + 1]])) for j in range(len(cand) - 1)] + [n - 1]
    corners = []
    for j, c in enumerate(cand):
        corners.append({'n': j + 1, 'apex_i': int(c), 'a': bounds[j], 'b': bounds[j + 1],
                        'apex_d': round(float(ref['d'][c])), 'apex_kmh': round(float(ref['v'][c]), 1)})
    return corners


def corner_metrics(r, c):
    a, b, ap = c['a'], c['b'], c['apex_i']
    w = int(60 / STEP)
    lo, hi = max(a, ap - w), min(b, ap + w)
    mi = lo + int(np.argmin(r['v'][lo:hi]))
    brk_idx = np.flatnonzero(r['brk'][a:mi + 1] > 0.10)
    thr_idx = np.flatnonzero(r['thr'][mi:b] >= 0.90)
    dt = np.diff(r['t'][a:b + 1])
    coast = (r['thr'][a:b] < 0.05) & (r['brk'][a:b] < 0.05) & (r['v'][a:b] > 30)
    return {
        'time': float(r['t'][b] - r['t'][a]),
        'brake_d': float(r['d'][a + brk_idx[0]]) if len(brk_idx) else None,
        'brake_peak': float(r['brk'][a:mi + 1].max()),
        'min_kmh': float(r['v'][mi]),
        'min_d': float(r['d'][mi]),
        'full_thr_d': float(r['d'][mi + thr_idx[0]]) if len(thr_idx) else None,
        'coast_s': float(dt[coast].sum()),
        'end_kmh': float(r['v'][b]),
    }


def _med(xs):
    xs = [x for x in xs if x is not None]
    return float(np.median(xs)) if xs else None


def analyse(path, session_num=None):
    ch, info = read(path)
    meta = session_meta(info)
    laps, L = split_laps(ch, info)
    res = {'file': path.rsplit('/', 1)[-1], **meta, 'track_len_m': round(L) if L else None,
           'laps': [{k: v for k, v in lp.items() if k != 'idx'} for lp in laps]}
    if not L or 'Speed' not in ch:
        res['focus'] = None; res['why_no_focus'] = 'no track length or speed channel'
        return res, None
    # pick the session to coach: race if there is one with clean laps, else the one with most clean laps
    good = lambda lp: lp['verdict'] == 'clean' and lp['lap_time']
    by_s = {}
    for lp in laps:
        by_s.setdefault(lp['session_num'], []).append(lp)
    if session_num is None:
        ranked = sorted(by_s, key=lambda s: (sum(map(good, by_s[s])) >= 3 and 'Race' in str(by_s[s][0]['session_type']),
                                              sum(map(good, by_s[s]))), reverse=True)
        session_num = ranked[0] if ranked else None
    sl = by_s.get(session_num, [])
    clean = [lp for lp in sl if good(lp)]
    # throw away clean laps far off the pace (traffic, yellow flags): > 107% of best
    if clean:
        best_t = min(lp['lap_time'] for lp in clean)
        clean = [lp for lp in clean if lp['lap_time'] <= best_t * 1.07]
    res['coached_session'] = {'session_num': session_num, 'type': sl[0]['session_type'] if sl else None,
                              'laps_driven': len(sl), 'clean_laps': len(clean)}
    timed = [lp['lap_time'] for lp in clean]
    if timed:
        res['coached_session'].update({'best': round(min(timed), 3), 'median': round(float(np.median(timed)), 3),
                                       'spread_sd': round(float(np.std(timed)), 3)})
    if len(clean) < 3:
        res['focus'] = None; res['why_no_focus'] = f'only {len(clean)} clean laps in that session (need 3)'
        return res, None
    rs = {lp['lap']: resample(ch, lp, L) for lp in clean}
    ref_lap = min(clean, key=lambda lp: lp['lap_time'])['lap']
    ref = rs[ref_lap]
    corners = find_corners(ref)
    others = [k for k in rs if k != ref_lap]
    per = {k: [corner_metrics(rs[k], c) for c in corners] for k in rs}
    out_c = []
    for j, c in enumerate(corners):
        R = per[ref_lap][j]
        loss = [per[k][j]['time'] - R['time'] for k in others]
        diff = lambda f: (_med([per[k][j][f] for k in others]) - R[f]) if R[f] is not None and _med([per[k][j][f] for k in others]) is not None else None
        out_c.append({**{k: c[k] for k in ('n', 'apex_d', 'apex_kmh')},
                      'seg_from_d': round(float(ref['d'][c['a']])), 'seg_to_d': round(float(ref['d'][c['b']])),
                      'median_loss_s': round(float(np.median(loss)), 3), 'loss_sd': round(float(np.std(loss)), 3),
                      'best': {k: (round(v, 2) if isinstance(v, float) else v) for k, v in R.items()},
                      'typical_minus_best': {
                          'brake_m': _r(diff('brake_d')), 'min_kmh': _r(diff('min_kmh')),
                          'full_thr_m': _r(diff('full_thr_d')), 'coast_s': _r(diff('coast_s'), 2),
                          'end_kmh': _r(diff('end_kmh'))}})
    res['corners'] = out_c
    # off-tracks by corner (whole file, every session)
    offs = []
    for lp in laps:
        for d in lp['off_track_d']:
            cn = next((c['n'] for c in out_c if c['seg_from_d'] <= d < c['seg_to_d']), out_c[-1]['n'])
            offs.append({'session_type': lp['session_type'], 'lap': lp['lap'], 'd': d, 'corner': cn})
    res['off_tracks'] = offs
    coast_pct = [float(np.sum(np.diff(r['t'])[((r['thr'] < .05) & (r['brk'] < .05) & (r['v'] > 30))[:-1]]) / r['t'][-1] * 100) for r in rs.values()]
    res['coasting_pct_median'] = round(float(np.median(coast_pct)), 1)
    res['focus'] = pick_focus(out_c, ref_lap, clean)
    res['ref_lap'] = ref_lap
    typical = min(others, key=lambda k: abs(next(lp['lap_time'] for lp in clean if lp['lap'] == k) - res['coached_session']['median']))
    res['typical_lap'] = typical
    return res, {'ref': ref, 'typical': rs[typical], 'all': rs, 'corners': corners}


def _r(x, nd=1):
    return None if x is None else round(x, nd)


def pick_focus(out_c, ref_lap, clean):
    c = max(out_c, key=lambda c: c['median_loss_s'])
    d = c['typical_minus_best']
    scores = []
    if d['brake_m'] is not None and d['brake_m'] < -4:
        scores.append((-d['brake_m'] / 5, 'brake_earlier', f"you brake {-d['brake_m']:.0f} m earlier than on your best lap"))
    if d['min_kmh'] is not None and d['min_kmh'] < -1.5:
        scores.append((-d['min_kmh'] / 2, 'slower_apex', f"you carry {-d['min_kmh']:.1f} km/h less through the slowest point"))
    if d['full_thr_m'] is not None and d['full_thr_m'] > 8:
        scores.append((d['full_thr_m'] / 10, 'late_throttle', f"you get back to full throttle {d['full_thr_m']:.0f} m later"))
    if d['coast_s'] is not None and d['coast_s'] > 0.12:
        scores.append((d['coast_s'] / 0.15, 'coasting', f"you coast {d['coast_s']:.2f} s longer (off both pedals)"))
    if d['end_kmh'] is not None and d['end_kmh'] < -2:
        scores.append((-d['end_kmh'] / 3, 'slow_exit', f"you reach the next braking zone {-d['end_kmh']:.1f} km/h slower (weaker exit)"))
    scores.sort(reverse=True)
    lt = next(lp['lap_time'] for lp in clean if lp['lap'] == ref_lap)
    return {'corner': c['n'], 'apex_d': c['apex_d'], 'apex_kmh': c['apex_kmh'],
            'median_loss_s': c['median_loss_s'], 'loss_sd': c['loss_sd'],
            'ref_lap': ref_lap, 'ref_lap_time': lt,
            'kind': scores[0][1] if scores else 'mixed',
            'what': scores[0][2] if scores else 'no single input stands out; the time is spread over the corner',
            'also': [s[2] for s in scores[1:3]]}


def fmt_lap(s):
    if s is None:
        return '-'
    m, sec = divmod(s, 60)
    return f'{int(m)}:{sec:06.3f}' if m else f'{sec:.3f}'


def summary(path: str) -> dict:
    """What is worth telling the driver about one file: the session, lap times, and one thing to
    work on, or the plain reason there is none."""
    res, _ = analyse(path)
    cs, f = res.get('coached_session') or {}, res.get('focus')
    out = {'file': res['file'], 'track': res.get('track'), 'track_config': res.get('track_config'), 'car': res.get('car'),
           'event_type': res.get('event_type'), 'subsession_id': res.get('subsession_id') or None,
           'session': cs.get('type'), 'laps_driven': cs.get('laps_driven'), 'clean_laps': cs.get('clean_laps'),
           'best_lap': fmt_lap(cs.get('best')), 'median_lap': fmt_lap(cs.get('median')), 'lap_spread_s': cs.get('spread_sd'),
           'coasting_pct': res.get('coasting_pct_median'),
           'off_tracks_by_corner': sorted({o['corner'] for o in res.get('off_tracks') or []}), 'takeaway': None}
    if not f:
        out['no_takeaway_because'] = res.get('why_no_focus') or 'no focus found'
    elif (cs.get('clean_laps') or 0) < MIN_CLEAN:
        out['no_takeaway_because'] = f"only {cs.get('clean_laps')} clean laps (need {MIN_CLEAN})"
    elif f['median_loss_s'] < MIN_LOSS:
        out['no_takeaway_because'] = f"the biggest loss in any corner is {f['median_loss_s']:.2f} s a lap: nothing stands out"
    else:
        out['takeaway'] = {'corner': f['corner'], 'corner_at_km': round(f['apex_d'] / 1000, 2),
                           'lap_km': round((res.get('track_len_m') or 0) / 1000, 2), 'apex_kmh': f['apex_kmh'],
                           'loss_per_lap_s': f['median_loss_s'], 'kind': f['kind'], 'what': f['what'], 'also': f.get('also') or [],
                           'best_lap_num': f['ref_lap']}
        out['corners'] = [{'corner': c['n'], 'at_km': round(c['apex_d'] / 1000, 2), 'apex_kmh': c['apex_kmh'],
                           'loss_per_lap_s': c['median_loss_s']} for c in sorted(res['corners'], key=lambda c: -c['median_loss_s'])[:5]]
    return out
