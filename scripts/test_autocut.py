#!/usr/bin/env python3
"""autocut.py 最小测试（不需要语音识别和 ffmpeg）。运行：python3 -I test_autocut.py
P0-n 标注对应 2026-11-30 剪辑师审稿（_research/editing-skill-2026-11/eval/review-expert.md）的回归用例。"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import autocut  # noqa: E402

os.environ["YIYA_WORKSPACE"] = tempfile.mkdtemp()  # 测试不碰学员真实的 ~/yiya-workspace/cut-prefs.json


def words(*items):
    """items: (文字, 起, 止, 末尾标点)；字在区间里均分"""
    out = []
    for text, s, e, p in items:
        step = (e - s) / len(text)
        for i, ch in enumerate(text):
            out.append({"t": ch, "s": round(s + i * step, 3), "e": round(s + (i + 1) * step, 3)})
        if p:
            out[-1]["p"] = p
    return out


class AutoCutTest(unittest.TestCase):
    def setUp(self):
        self.ph = autocut.phrases_from(words(
            ("今天聊三个坑", 0.5, 2.0, "。"),
            ("第一个坑是把停顿都删了", 2.8, 5.0, "。"),
            ("第一个坑是把停顿都删光了", 5.6, 8.2, "。"),
            ("饿了", 8.9, 9.3, ""),
            ("第二个坑是留错了那一遍", 9.8, 12.0, "。"),
        ))

    def test_phrases_split_on_gap_and_punct(self):
        self.assertEqual([p["id"] for p in self.ph], ["p01", "p02", "p03", "p04", "p05"])

    def test_retake_keeps_last(self):
        clusters, _ = autocut.find_retakes(self.ph)
        self.assertEqual(clusters[0]["keep"], "p03")
        self.assertEqual(clusters[0]["drop"], ["p02"])
        self.assertTrue(clusters[0]["sure"])
        self.assertNotIn("p05", clusters[0]["members"])  # 「第一个坑」和「第二个坑」不是同一句

    def test_reworded_retake_is_unsure_for_model_to_judge(self):
        ph = autocut.phrases_from(words(("第一个坑是把停顿都删了", 0, 2, "。"), ("第一个坑是把所有的停顿全部删光", 2.6, 5, "。")))
        clusters, _ = autocut.find_retakes(ph)
        self.assertFalse(clusters[0]["sure"])  # 改了措辞的重说和排比，靠用字分不开，交给模型看意思

    def test_unrecognized_short_sound_is_filler(self):
        drop, _ = autocut.find_fillers(self.ph)
        self.assertEqual([f["id"] for f in drop], ["p04"])

    def test_P0_2_parallelism_not_sure(self):
        ph = autocut.phrases_from(words(("不是因为你不够努力", 0, 2, "，"), ("不是因为你不够聪明", 2.5, 4.5, "，"),
                                        ("而是方向错了", 5, 6.5, "。")))
        clusters, _ = autocut.find_retakes(ph)
        self.assertTrue(clusters and not clusters[0]["sure"])

    def test_P0_3_unsure_retake_goes_to_ask_not_drop(self):
        d = tempfile.mkdtemp()
        w = words(("不是因为你不够努力", 0, 2, "，"), ("不是因为你不够聪明", 2.5, 4.5, "。"))
        src = os.path.join(d, "fake.wav")
        open(src, "wb").write(b"0")
        json.dump({"meta": {"source": src, "sha256": "x", "duration": 5.0, "warnings": []}, "words": w},
                  open(os.path.join(d, "words.json"), "w"))
        real = autocut.silences
        autocut.silences = lambda *a, **k: [(4.6, 5.0)]  # 不跑 ffmpeg
        try:
            autocut.analyze(d)
        finally:
            autocut.silences = real
        dec = json.load(open(os.path.join(d, "decisions.json")))
        self.assertEqual(dec["drop"], [])
        self.assertEqual([a["id"] for a in dec["ask"]], ["p01"])
        self.assertEqual(dec["plan_sha"], autocut.plan_sha(autocut.phrases_from(w)))

    def test_P0_9_stale_decisions_moved_aside_when_phrasing_changes(self):
        d = tempfile.mkdtemp()
        src = os.path.join(d, "fake.wav")
        open(src, "wb").write(b"0")
        meta = {"source": src, "sha256": "x", "duration": 5.0, "warnings": []}
        json.dump({"meta": meta, "words": words(("第一句话说完了", 0, 2, "。"), ("第二句话也说完", 2.6, 4.5, "。"))},
                  open(os.path.join(d, "words.json"), "w"))
        json.dump({"plan_sha": "旧的", "drop": [{"id": "p01", "text": "别的句子"}]}, open(os.path.join(d, "decisions.json"), "w"))
        real = autocut.silences
        autocut.silences = lambda *a, **k: []
        try:
            autocut.analyze(d)
        finally:
            autocut.silences = real
        self.assertTrue(os.path.exists(os.path.join(d, "decisions.stale.json")))
        self.assertNotEqual(json.load(open(os.path.join(d, "decisions.json")))["plan_sha"], "旧的")

    def test_P0_8_drop_list_sorted_by_time(self):
        d = tempfile.mkdtemp()
        src = os.path.join(d, "fake.wav")
        open(src, "wb").write(b"0")
        w = words(("这一句说了两遍", 0, 1.5, "。"), ("这一句说了两遍", 2.0, 3.5, "。"), ("嗯", 4.0, 4.3, ""), ("然后", 6.0, 6.4, ""),
                  ("结尾这句话", 7, 8, "。"))
        json.dump({"meta": {"source": src, "sha256": "x", "duration": 9.0, "warnings": []}, "words": w},
                  open(os.path.join(d, "words.json"), "w"))
        real = autocut.silences
        autocut.silences = lambda *a, **k: []
        try:
            c = autocut.analyze(d)
        finally:
            autocut.silences = real
        by = {p["id"]: p["s"] for p in c["phrases"]}
        starts = [by[x["id"]] for x in json.load(open(os.path.join(d, "decisions.json")))["drop"]]
        self.assertEqual(starts, sorted(starts))  # 报告编号＝合集顺序＝时间顺序

    def test_P0_4_short_meaningful_lines_not_deleted(self):
        ph = autocut.phrases_from(words(("第一", 0, 0.4, "，"), ("对", 1, 1.3, "。"), ("真的", 2, 2.5, "！"), ("好棒", 3, 3.5, "！")))
        drop, ask = autocut.find_fillers(ph)
        self.assertEqual(drop, [])
        self.assertEqual([a["text"] for a in ask], ["好棒！"])  # 第一/对/真的 不碰；其余带标点的只问

    def test_P0_5_e_wai_not_split(self):
        self.assertEqual(len(autocut.phrases_from(words(("额外的费用要提前说清楚", 0, 3, "。")))), 1)
        ph = autocut.phrases_from(words(("嗯第三个好处就是说你会更自律", 0, 3, "。")))
        self.assertEqual(ph[0]["text"], "嗯")
        self.assertIn("就是说", ph[1]["text"])

    def test_leading_ah_split_when_real_silence(self):
        w = words(("啊第一步先想清楚", 0, 2.4, "。"))  # 识别把「啊」和「第」首尾相接
        self.assertEqual(len(autocut.phrases_from(w)), 1)
        ph = autocut.phrases_from(w, sil=[(0.3, 0.7)])  # 原片里「啊」后面其实停了 0.4 秒
        self.assertEqual(ph[0]["text"], "啊")

    def test_last_take_missing_content_flagged(self):
        ph = autocut.phrases_from(words(("第二个好处是脑子特别清楚做决定特别快", 0, 4, "。"), ("第二个好处是脑子特别清楚", 4.6, 7, "。")))
        clusters, _ = autocut.find_retakes(ph)
        self.assertFalse(clusters[0]["sure"])
        self.assertIn("做决定特别快", clusters[0]["flags"][0])

    def test_no_punct_transcript_short_lines_only_asked(self):
        ph = autocut.phrases_from(words(("饿了", 0, 0.4, ""), ("好吧", 1, 1.4, ""), ("嗯", 2, 2.2, "")))
        drop, ask = autocut.find_fillers(ph, trust_punct=False)
        self.assertEqual([d["text"] for d in drop], ["嗯"])  # 词表里的照删
        self.assertEqual(sorted(a["text"] for a in ask), ["好吧", "饿了"])

    def test_undo_restores_by_report_number_and_learns(self):
        d, ws = tempfile.mkdtemp(), tempfile.mkdtemp()
        old_ws, os.environ["YIYA_WORKSPACE"] = os.environ.get("YIYA_WORKSPACE"), ws
        try:
            src = os.path.join(d, "fake.wav")
            open(src, "wb").write(b"0")
            w = words(("第一句话说完了", 0, 2, "。"), ("好吧", 2.6, 3.0, ""), ("第二句话也说完", 3.6, 5.5, "。"), ("嗯", 6, 6.2, ""))
            json.dump({"meta": {"source": src, "sha256": "x", "duration": 7.0, "warnings": []}, "words": w},
                      open(os.path.join(d, "words.json"), "w"))
            real = autocut.silences
            autocut.silences = lambda *a, **k: []
            try:
                autocut.analyze(d)
                res = autocut.undo(d, [1])  # 第 1 条＝时间最早的「好吧」
                self.assertEqual(res["restored"], ["好吧"])
                self.assertEqual(res["learned_keep_words"], ["好吧"])
                os.remove(os.path.join(d, "decisions.json"))
                autocut.analyze(d)  # 下一次分析不再把「好吧」当语气词
            finally:
                autocut.silences = real
            texts = [x["text"] for x in json.load(open(os.path.join(d, "decisions.json")))["drop"]]
            self.assertEqual(texts, ["嗯"])
        finally:
            os.environ["YIYA_WORKSPACE"] = old_ws

    def test_two_undos_without_rerender_use_report_numbers(self):
        d = tempfile.mkdtemp()
        src = os.path.join(d, "fake.wav")
        open(src, "wb").write(b"0")
        w = words(("第一句话说完了", 0, 2, "。"), ("嗯", 2.6, 2.8, ""), ("第二句话也说完", 3.6, 5.5, "。"), ("啊", 6, 6.2, ""),
                  ("第三句也说完了", 7, 9, "。"), ("呃", 9.6, 9.8, ""))
        json.dump({"meta": {"source": src, "sha256": "x", "duration": 10.0, "warnings": []}, "words": w},
                  open(os.path.join(d, "words.json"), "w"))
        real = autocut.silences
        autocut.silences = lambda *a, **k: []
        try:
            autocut.analyze(d)
        finally:
            autocut.silences = real
        dec = json.load(open(os.path.join(d, "decisions.json")))
        self.assertEqual([x["text"] for x in dec["drop"]], ["嗯", "啊", "呃"])
        # 假装出过 v1：报告编号 1 嗯、2 啊、3 呃
        open(os.path.join(d, "cut_v1.mp4"), "wb").write(b"0")
        json.dump(dec, open(os.path.join(d, "decisions_v1.json"), "w"))
        self.assertEqual(autocut.undo(d, [1])["restored"], ["嗯"])
        self.assertEqual(autocut.undo(d, [3])["restored"], ["呃"])  # 没重新出片，第 3 条仍是「呃」，不是错位后的空号
        left = [x["text"] for x in json.load(open(os.path.join(d, "decisions.json")))["drop"]]
        self.assertEqual(left, ["啊"])

    def test_ntsc_fps_kept(self):
        self.assertAlmostEqual(autocut.fps_of({"streams": [{"codec_type": "video", "avg_frame_rate": "30000/1001"}]}), 29.97, places=2)
        self.assertEqual(autocut.fps_of({"streams": [{"codec_type": "video", "avg_frame_rate": "30/1"}]}), 30)

    def test_scan_catches_leftover_retake_and_missing_line(self):
        cand = {"phrases": autocut.phrases_from(words(("今天讲三个方法", 0, 2, "。"), ("第一个方法是先写主线", 2.5, 5, "。"),
                                                         ("第二个方法是删掉废话", 5.5, 8, "。")))}
        heard = words(("今天讲三个方法", 0, 2, "。"), ("今天讲三个方法", 2.4, 4.4, "。"), ("第二个方法是删掉废话", 5, 7.5, "。"))
        r = autocut.scan(cand, set(), heard)
        self.assertFalse(r["pass"])
        self.assertEqual(r["kept_but_missing"], ["第一个方法是先写主线。"])
        self.assertEqual(len(r["leftover_retakes"]), 1)
        ok = autocut.scan(cand, set(), words(("今天讲三个方法", 0, 2, "。"), ("第一个方法是先写主线", 2.5, 5, "。"),
                                             ("第二个方法是删掉废话", 5.5, 8, "。")))
        self.assertTrue(ok["pass"])

    def test_frame_align_whole_frames_no_overlap(self):
        r = autocut.frame_align([[0.11, 1.02], [1.01, 2.5], [3.0, 3.01]], 30)
        for s, e in r:
            self.assertAlmostEqual(s * 30, round(s * 30), places=6)
            self.assertAlmostEqual(e * 30, round(e * 30), places=6)
        self.assertGreaterEqual(r[1][0], r[0][1])  # 不重叠
        self.assertEqual(len(r), 2)  # 不到一帧的碎段丢掉

    def test_intentional_repeat_not_sure(self):
        for first, second in (("为什么？", "为什么我要这样说"), ("第一，", "第一个方法是先写主线")):
            ok, sim, _ = autocut.same_take(first, second)
            self.assertTrue(ok)
            self.assertLess(sim, autocut.SIM_SURE, first)
        self.assertEqual(autocut.same_take("我们今天要讲", "我们今天要讲的是怎么剪")[1], 1.0)  # 真半截照旧有把握

    def test_kept_repeat_passes_proof(self):
        cand = {"phrases": autocut.phrases_from(words(("真的很重要", 0, 1.5, "，"), ("真的很重要", 2, 3.5, "。")))}
        heard = words(("真的很重要", 0, 1.5, "，"), ("真的很重要", 2, 3.5, "。"))
        self.assertFalse(autocut.scan(cand, set(), heard)["pass"])  # 没说明是故意的：拦下
        r = autocut.scan(cand, set(), heard, keep_repeats=["p01"])  # 学员说两遍都要：放行
        self.assertTrue(r["pass"])
        self.assertEqual(len(r["intended_repeats"]), 1)

    def test_P0_6_hook_does_not_eat_next_sentence(self):
        ph = autocut.phrases_from(words(("开场白讲一下", 0, 2, "。"), ("这一步就已经错了", 2.5, 4.5, "。"), ("下一句开始", 4.6, 6, "。")))
        r = autocut.ranges_for(ph, set(), set(), 6.5, hook=["p02"])
        self.assertLessEqual(r[0][1], 4.6)

    def test_P0_7_margins_do_not_pull_back_deleted_words(self):
        ph = autocut.phrases_from(words(("保留这一句", 0, 2.0, "。"), ("删掉这一句", 2.05, 3.0, "。"), ("后面这一句", 3.6, 5, "。")))
        r = autocut.ranges_for(ph, {"p02"}, set(), 5.5)
        self.assertLessEqual(r[0][1], 2.05)
        self.assertGreaterEqual(r[1][0], 3.0)

    def test_P0_1_voiced_gap_not_compressed(self):
        ph = autocut.phrases_from(words(("这个牌子叫", 0, 1.0, ""), ("性价比很高", 3.0, 4.2, "。")))
        r = autocut.ranges_for(ph, set(), set(), 4.5, voiced={"p02"})
        self.assertEqual(len(r), 1)  # 中间 2 秒有没认出的声音：原样连着
        self.assertGreater(autocut.voiced_len(1.0, 3.0, [(1.0, 1.2), (2.6, 3.0)]), 1.3)

    def test_long_pause_compressed_to_lead_plus_tail(self):
        r = autocut.ranges_for(self.ph, {"p02", "p04"}, set(), 12.5)
        joint = (r[0][1] - self.ph[0]["e"]) + (self.ph[2]["s"] - r[1][0])
        self.assertAlmostEqual(joint, autocut.LEAD + autocut.TAIL, places=2)

    def test_hook_moves_to_front_and_validates(self):
        r = autocut.ranges_for(self.ph, {"p02", "p04"}, set(), 12.5, hook=["p05"])
        self.assertAlmostEqual(r[0][0], self.ph[4]["s"] - autocut.LEAD, places=2)
        with self.assertRaises(SystemExit):
            autocut.ranges_for(self.ph, set(), set(), 12.5, hook=["p01", "p03"])  # 不连着

    def test_tail_repeat_listed(self):
        ph = autocut.phrases_from(words(("这个功能其实很简单", 0, 2, ""), ("很简单你只要点一下", 2.5, 4.5, "。")))
        _, tails = autocut.find_retakes(ph)
        self.assertEqual(tails[0]["repeat"], "很简单")

    def test_inside_kept_range_not_rechecked(self):
        ph = autocut.phrases_from(words(("开头这一句", 0.5, 2.0, "。"), ("被删的这一句", 2.6, 4.0, "。"), ("后面这一句", 4.6, 6.0, "。"),
                                        ("最后这一句", 6.6, 8.0, "。")))
        rngs = [[0.38, 2.2], [4.48, 8.5]]
        # 只有整句（前后各 0.35 秒）都在保留区间里、离剪点远的句子算「原样拷贝」；挨着剪点的照旧要回查
        self.assertEqual(autocut.inside(ph, rngs), {"p04"})
        cand = {"phrases": ph}
        heard = words(("开头这一句", 0.5, 2.0, "。"), ("后面这一句", 2.6, 4.0, "。"), ("最后这一局", 4.6, 6.0, "。"))
        self.assertTrue(autocut.scan(cand, {"p02"} | autocut.inside(ph, rngs), heard)["pass"])  # 识别前后不一致不拦
        self.assertFalse(autocut.scan(cand, {"p02"} | autocut.inside(ph, rngs), heard[:5])["pass"])  # 剪点旁的句子丢了照样拦

    def test_snap_only_shrinks(self):
        r = autocut.snap([[0.4, 2.3], [5.2, 8.36]], [(1.9, 5.5)])
        self.assertAlmostEqual(r[0][1], 1.9 + autocut.TAIL, places=3)
        self.assertAlmostEqual(r[1][0], 5.5 - autocut.LEAD, places=3)

    def test_snap_never_eats_kept_words(self):
        # 2026-12-04 专业审 P0：句尾轻读的字被当成静音，段尾收到「静音开始＋0.2 秒」，吃掉了字
        ph = autocut.phrases_from(words(("包括手机和平板电脑这个视频", 160.0, 170.19, "。"), ("这个也是", 170.77, 171.4, "")))
        r = autocut.snap([[159.88, 170.39], [170.65, 171.6]], [(169.77, 170.96)], ph)
        self.assertGreaterEqual(r[0][1], 170.19 + autocut.WORD_PAD - 1e-6)  # 不收进「视频」
        self.assertLessEqual(r[0][1], 170.39)  # 仍然只往里收
        self.assertAlmostEqual(autocut.snap([[0.4, 2.3]], [(1.9, 5.5)], [{"s": 0.5, "e": 1.5}])[0][1], 1.9 + autocut.TAIL, places=3)


@unittest.skipUnless(autocut.shutil.which("ffmpeg"), "需要 ffmpeg")
class AdaptiveSilenceTest(unittest.TestCase):
    """静音门槛按素材自适应：正常音量的素材仍是 -35；整体很轻的声音门槛跟着降，轻读的尾巴不被当静音。"""

    def make(self, path, loud_db, tail_db):
        import subprocess
        a, t = 10 ** (loud_db / 20), 10 ** (tail_db / 20)
        expr = f"if(lt(t,2),{a}*sin(2*PI*220*t),if(lt(t,2.6),{t}*sin(2*PI*220*t),if(lt(t,3.6),0,{a}*sin(2*PI*220*t))))"
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", f"aevalsrc=exprs='{expr}':s=48000:d=6", path], check=True)

    def test_normal_level_keeps_old_threshold(self):
        d = tempfile.mkdtemp()
        p = os.path.join(d, "n.wav")
        self.make(p, -12, -40)
        self.assertEqual(autocut.silences.__module__, "avsync")
        from avsync import silence_db
        self.assertEqual(silence_db(p), -35.0)

    def test_quiet_recording_tail_not_silence(self):
        d = tempfile.mkdtemp()
        p = os.path.join(d, "q.wav")
        self.make(p, -28, -46)  # 整体很轻（像降噪后 -30 LUFS 的播客），句尾比说话声低 18 dB
        from avsync import silence_db
        thr = silence_db(p)
        self.assertLess(thr, -42.0)
        sil = autocut.silences(p)
        self.assertFalse(any(a < 2.4 and b > 2.2 for a, b in sil), sil)  # 2.0–2.6 秒的轻尾巴不算静音
        self.assertTrue(any(a <= 2.7 and b >= 3.5 for a, b in sil), sil)  # 真静音还在
        old = autocut.silences(p, "-35dB")
        self.assertTrue(any(a < 2.4 and b > 2.2 for a, b in old), old)  # 旧的固定 -35 会把尾巴当静音（复现）


@unittest.skipUnless(autocut.shutil.which("ffmpeg"), "需要 ffmpeg")
class AvSyncTest(unittest.TestCase):
    """用 ffmpeg 现场生成会动的画面＋噪声声音，验证口型测量：自己比自己≈0，声音推迟 0.1 秒能测出来。"""

    @classmethod
    def setUpClass(cls):
        import subprocess
        cls.d = tempfile.mkdtemp()
        cls.src = os.path.join(cls.d, "src.mp4")
        cls.late = os.path.join(cls.d, "late.mp4")
        ff = ["ffmpeg", "-nostdin", "-v", "error", "-y"]
        subprocess.run(ff + ["-f", "lavfi", "-i", "testsrc2=s=160x120:r=30:d=4", "-f", "lavfi", "-i",
                             "anoisesrc=d=4:c=pink:a=0.5", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", cls.src], check=True)
        subprocess.run(ff + ["-i", cls.src, "-itsoffset", "0.1", "-i", cls.src, "-map", "0:v", "-map", "1:a", "-c", "copy", cls.late], check=True)

    def test_self_is_in_sync(self):
        from avsync import sync_check
        r = sync_check(self.src, self.src, [[0.0, 3.5]], 30)
        self.assertTrue(r["measurable"])
        self.assertLessEqual(r["max_ms"], 34)

    def test_delayed_audio_caught(self):
        from avsync import sync_check
        r = sync_check(self.late, self.src, [[0.0, 3.5]], 30)
        self.assertFalse(r["pass"])
        self.assertGreaterEqual(r["max_ms"], 80)


@unittest.skipUnless(autocut.shutil.which("ffmpeg"), "需要 ffmpeg")
class AudioOnlyTest(unittest.TestCase):
    """1.2.0：纯音频进、音频出；剪点 15ms 等功率交叉淡化（不再各自淡到零出现「掉坑」）。"""

    @classmethod
    def setUpClass(cls):
        import subprocess
        cls.d = tempfile.mkdtemp()
        cls.src = os.path.join(cls.d, "noise.wav")
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", "anoisesrc=d=4:c=pink:a=0.3:r=48000",
                        "-ac", "1", cls.src], check=True)

    def _pcm(self, path):
        import array
        import wave
        with wave.open(path) as w:
            return array.array("h", w.readframes(w.getnframes())), w.getframerate()

    def test_crossfade_keeps_length_and_no_dip(self):
        from avsync import audio_cut
        out = os.path.join(self.d, "cut.wav")
        audio_cut(self.src, [[0.0, 1.0], [2.0, 3.0]], out)
        pcm, sr = self._pcm(out)
        self.assertAlmostEqual(len(pcm) / sr, 2.0, delta=0.002)  # 交叉淡化不改总时长

        def rms(a, b):
            seg = pcm[a:b]
            return (sum(x * x for x in seg) / len(seg)) ** 0.5
        win = int(0.005 * sr)
        steady = rms(int(0.3 * sr), int(0.7 * sr))
        around = min(rms(i, i + win) for i in range(int(0.98 * sr), int(1.02 * sr), win))
        self.assertGreater(around, steady * 0.5)  # 剪点附近没有「掉坑」（旧做法 30ms 淡到零会掉到接近 0）

    def test_removed_reel_has_gaps(self):
        from avsync import audio_cut
        out = os.path.join(self.d, "removed.wav")
        audio_cut(self.src, [[0.0, 0.5], [1.0, 1.5]], out, gap=0.4)
        pcm, sr = self._pcm(out)
        self.assertAlmostEqual(len(pcm) / sr, 1.4, delta=0.002)
        mid = pcm[int(0.55 * sr):int(0.85 * sr)]
        self.assertEqual(max(abs(x) for x in mid), 0)

    def test_m4a_output_and_version_finder(self):
        from avsync import audio_cut
        w = tempfile.mkdtemp()
        audio_cut(self.src, [[0.0, 1.0]], os.path.join(w, "cut_v1.m4a"))
        open(os.path.join(w, "cut_v2.wav"), "wb").close()
        self.assertEqual(autocut.cut_file(w, 1), os.path.join(w, "cut_v1.m4a"))
        self.assertEqual(autocut.next_version(w), 3)  # 音频成片也算版本，不会覆盖
        info = autocut.probe(os.path.join(w, "cut_v1.m4a"))
        self.assertIsNone(autocut.vstream(info))  # 纯音频出音频，不是 mp4 视频


class VersionNumberTest(unittest.TestCase):
    def test_next_version_is_max_plus_one_after_deletes(self):
        d = tempfile.mkdtemp()
        for f in ("cut_v1.mp4", "cut_v5.m4a", "cut_v3.ranges.json"):
            open(os.path.join(d, f), "w").close()
        self.assertEqual(autocut.next_version(d), 6)  # 学员删了 v2–v4 也不会重号成 v2


if __name__ == "__main__":
    unittest.main()
