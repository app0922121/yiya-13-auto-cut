#!/usr/bin/env python3
"""口型同步实测（yiya-13-auto-cut 用）：成片里抽几个点，声音和画面各自对到原片，看偏移差多少。
只用标准库＋ffmpeg。画面测量精度约一帧，门槛默认 40 毫秒。"""
import array
import subprocess


def _pcm(path, t, d, rate=4000):
    r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{max(0.0, t):.3f}", "-i", path, "-t", f"{d:.3f}",
                        "-ac", "1", "-ar", str(rate), "-f", "s16le", "-"], capture_output=True)
    a = array.array("h")
    a.frombytes(r.stdout[: len(r.stdout) // 2 * 2])
    return a


def _frames(path, t, n):
    r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{max(0.0, t):.3f}", "-i", path, "-frames:v", str(n),
                        "-vf", "scale=24:24,format=gray", "-f", "rawvideo", "-"], capture_output=True)
    b = r.stdout
    return [b[i * 576:(i + 1) * 576] for i in range(len(b) // 576)]


def audio_lag(out_path, t_out, src, t_src, rate=4000, win=0.6, search=0.12):
    """成片 t_out 处的声音对应原片哪一刻：互相关找偏移（秒）；声音太小返回 None。"""
    a = _pcm(out_path, t_out, win, rate)
    b = _pcm(src, t_src - search, win + 2 * search, rate)
    if len(a) < rate * win * 0.9 or sum(abs(x) for x in a) / max(len(a), 1) < 200:
        return None
    best, lag = None, 0
    for k in range(0, len(b) - len(a) + 1):
        c = sum(a[i] * b[k + i] for i in range(0, len(a), 2))
        if best is None or c > best:
            best, lag = c, k
    return lag / rate - search


def video_lag(out_path, t_out, src, t_src, fps, span=4):
    """成片 t_out 那一帧最像原片 t_src 附近哪一帧（秒）；画面不动分不出来返回 None。"""
    f = _frames(out_path, t_out, 1)
    cands = _frames(src, t_src - span / fps, 2 * span + 1)
    if not f or len(cands) < 2 * span + 1:
        return None
    diffs = [sum(abs(x - y) for x, y in zip(f[0], c)) for c in cands]
    order = sorted(range(len(diffs)), key=lambda i: diffs[i])
    if diffs[order[1]] - diffs[order[0]] < 50:  # 前后几帧几乎一样：画面不动，测不了
        return None
    return (order[0] - span) / fps


def sync_check(out_path, src, rngs, fps, limit=0.04, points=6):
    """抽几个点量口型：同一时刻声音和画面各自对到原片的偏移之差，超过 limit 秒算不同步。"""
    res, t, starts = [], 0.0, []
    for s, e in rngs:
        starts.append(t)
        t += e - s
    step = max(1, len(rngs) // points)
    for i in range(0, len(rngs), step):
        s, e = rngs[i]
        if e - s < 0.8:
            continue
        mid = (e - s) / 2 - 0.3
        al = audio_lag(out_path, starts[i] + mid, src, s + mid)
        vl = video_lag(out_path, starts[i] + mid, src, s + mid, fps)
        res.append({"at": round(starts[i] + mid, 2), "audio": al, "video": vl,
                    "diff_ms": None if al is None or vl is None else round((al - vl) * 1000)})
    measured = [abs(r["diff_ms"]) for r in res if r["diff_ms"] is not None]
    return {"points": res, "max_ms": max(measured) if measured else None,
            "pass": all(m <= limit * 1000 for m in measured), "measurable": bool(measured)}
