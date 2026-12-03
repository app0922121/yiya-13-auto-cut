#!/usr/bin/env python3
"""声画工具（yiya-13-auto-cut 用）：① 口型同步实测：成片里抽几个点，声音和画面各自对到原片，看偏移差多少，
画面测量精度约一帧，门槛默认 40 毫秒；② 纯音频剪辑拼接：剪点 15ms 等功率交叉淡化（audio_cut）。只用标准库＋ffmpeg。"""
import array
import json
import math
import os
import subprocess
import wave

XFADE = 0.015  # 纯音频剪点：两段各借 7.5ms 做等功率交叉淡化（10–20ms，不再淡到零，听不到「掉坑」）
FADE = 0.03    # 「剪掉的部分」合集里每段首尾淡到零


def _die(problem, effect, fix):
    raise SystemExit(f"出了什么问题：{problem}\n会怎样：{effect}\n下一步：{fix}")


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


def audio_cut(src, rngs, out, speed=1.0, gap=0.0, xf=XFADE):
    """纯音频：整条解码成 48k PCM 按区间拼；相邻两段在剪点各借 xf/2 做等功率交叉淡化（总时长不变）。
    gap>0（「剪掉的部分」合集）：段间插静音、每段首尾淡到零。全文件首尾 5ms 淡入淡出防爆音。"""
    pr = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=channels", "-of", "json", src],
                        capture_output=True, text=True)
    chs = [int(s.get("channels") or 1) for s in json.loads(pr.stdout or "{}").get("streams", [])]
    ch, sr = min(2, max(chs or [1])), 48000
    r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", src, "-vn", "-ac", str(ch), "-ar", str(sr), "-f", "s16le", "-"],
                       capture_output=True)
    if r.returncode:
        _die("解码声音失败", "这一版没剪出来，原片没动", "把原文件转成 wav 或 m4a 再试")
    pcm = array.array("h", r.stdout[: len(r.stdout) // (2 * ch) * 2 * ch])
    n_all, half, res = len(pcm) // ch, (int(round(xf * sr / 2)) if gap <= 0 else 0), array.array("h")

    def fade(buf, n, inward):
        frames = len(buf) // ch
        for k in range(min(n, frames)):
            i = (k if inward else frames - 1 - k) * ch
            for c in range(ch):
                buf[i + c] = int(buf[i + c] * (k + 0.5) / n)
    for i, (s, e) in enumerate(rngs):
        a, b = max(0, int(round(s * sr)) - (half if i else 0)), min(n_all, int(round(e * sr)) + (half if i < len(rngs) - 1 else 0))
        seg = pcm[a * ch:max(a, b) * ch]
        if gap > 0:
            fade(seg, int(FADE * sr), True)
            fade(seg, int(FADE * sr), False)
            res.extend(array.array("h", bytes(int(gap * sr) * ch * 2)) if res else array.array("h"))
        x = min(2 * half, len(seg) // ch, len(res) // ch) if gap <= 0 else 0
        base = len(res) - x * ch
        for k in range(x):
            w = (k + 0.5) / x * math.pi / 2
            for c in range(ch):
                v = res[base + k * ch + c] * math.cos(w) + seg[k * ch + c] * math.sin(w)
                res[base + k * ch + c] = max(-32768, min(32767, int(round(v))))
        res.extend(seg[x * ch:])
    fade(res, int(0.005 * sr), True)
    fade(res, int(0.005 * sr), False)
    wav = out + ".tmp.wav"
    with wave.open(wav, "wb") as w:
        w.setnchannels(ch), w.setsampwidth(2), w.setframerate(sr), w.writeframes(res.tobytes())
    codec = {"m4a": ["-c:a", "aac", "-b:a", "192k"], "mp3": ["-c:a", "libmp3lame", "-b:a", "192k"]}.get(
        out.rsplit(".", 1)[-1].lower(), ["-c:a", "pcm_s16le"])
    tempo = ["-af", f"atempo={speed}"] if speed != 1.0 else []
    r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", wav] + tempo + codec + [out], capture_output=True, text=True)
    os.remove(wav)
    if r.returncode:
        _die(f"写出声音失败：{r.stderr.strip()[-160:]}", "这一版没剪出来，原片没动", "换 --audio-format wav 再试")
