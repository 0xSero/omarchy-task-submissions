"""Replay the decoder boundary. No sound device, FFmpeg, model or network."""
from itertools import groupby
from pathlib import Path
import random
import sys
import tracemalloc
import unittest

sys.path.insert(0, "/app")
from captions import Frame, RATE as S, render
from transcribe import transcribe


def signal(n, seed):
    """Deterministic PCM with distinguishable prefixes, tails and sample bytes."""
    return random.Random(seed).randbytes(2 * n)


def clip(pcm, start, end):
    return pcm[2 * start:2 * end]


def by_sample(frames, origin):
    """Small independent specification. Decide each sample, then group by adjacency."""
    kept = []
    clock = origin
    for frame in frames:
        if frame.pts is not None:
            clock = frame.pts
        for i in range(0, len(frame.pcm), 2):
            if clock >= origin and (not kept or clock > kept[-1][0]):
                kept.append((clock, frame.pcm[i:i + 2]))
            clock += 1
    for _, chunk in groupby(enumerate(kept), key=lambda t: t[1][0] - t[0]):
        samples = [s for _, s in chunk]
        yield samples[0][0], b"".join(x[1] for x in samples)


class Clock(unittest.TestCase):
    def verify(self, frames, jobs, *, pauses=(), fmt="srt", origin=0,
               replies=None, literal=None):
        """Job times below are on the decoder clock, not the display clock."""
        if replies is None:
            replies = [f"  Word {i}.  " for i in range(len(jobs))]
        self.assertEqual(len(replies), len(jobs))
        heard = [(a, a + len(raw) // 2, word.strip())
                 for (a, raw), word in zip(jobs, replies) if word.strip()]
        expected = literal if literal is not None else (
            render(heard, pauses, fmt, origin) if heard else None
        )
        calls = []

        def speech(raw):
            i = len(calls)
            calls.append(raw)
            if i >= len(replies):
                return "extra request"
            return replies[i]

        def run():
            return transcribe(iter(frames), list(pauses), speech, fmt, origin=origin)

        if heard:
            try:
                actual = run()
            except ValueError as exc:
                self.fail(f"lost a nonblank response across {len(jobs)} requests: {exc}")
        else:
            with self.assertRaisesRegex(ValueError, "^No speech found$"):
                run()
        self.assertEqual(len(calls), len(jobs), "wrong number of model requests")
        for i, (data, (clock, wanted)) in enumerate(zip(calls, jobs)):
            self.assertIsInstance(data, bytes)
            self.assertEqual(len(data), len(wanted), f"length of request {i} at {clock}")
            self.assertTrue(data == wanted, f"wrong samples in request {i} at {clock}")
        if heard:
            self.assertEqual(actual, expected)

    def test_interview_drop_out(self):
        a, b = signal(4*S, 7), signal(4*S, 9)
        jobs = [(2*S, a), (8*S, b)]
        frames = [Frame(start+i, clip(data, i, i+1600))
                  for start, data in jobs for i in range(0, 4*S, 1600)]
        replies = ["  Ready? ", " Go!\n"]
        self.verify(frames, jobs, replies=replies, literal=(
            "1\n00:00:02,000 --> 00:00:06,000\nReady?\n\n"
            "2\n00:00:08,000 --> 00:00:12,000\nGo!\n"))
        self.verify(frames, jobs, fmt="vtt", replies=replies, literal=(
            "WEBVTT\n\n00:00:02.000 --> 00:00:06.000\nReady?\n\n"
            "00:00:08.000 --> 00:00:12.000\nGo!\n"))
        self.verify(frames, jobs, fmt="txt", replies=replies, literal="Ready? Go!\n")

    def test_real_zeroes_are_not_missing_packets(self):
        soft = b"\x01\x00" * 300
        quiet = b"\x00\x00" * (S//2)
        start = S//8
        packet = soft + quiet + soft
        frames = [Frame(start, soft), Frame(None, quiet), Frame(None, soft),
                  Frame(start + len(packet)//2 + 1, quiet)]
        self.verify(frames, [(start, packet), (start+8601, quiet)])

    def test_video_zero_preroll_and_missing_pts_after_a_replay(self):
        for z in (-91*S+17, 0, 27*S+5):
            with self.subTest(origin=z):
                a = signal(600, 1)
                b = signal(450, 2)
                c = signal(300, 3)
                frames = [
                    Frame(z-200, a),       # keep the last 400
                    Frame(z+50, signal(100, 4)),  # decoded end 150, frontier 400
                    Frame(None, b),        # keep [400,600)
                    Frame(z+590, c),       # keep [600,890)
                    Frame(z+1200, signal(120, 6)),
                    Frame(z+920, signal(120, 7)),  # no going back to fill old holes
                    Frame(None, signal(80, 8)),
                ]
                first = a[400:] + b[500:] + c[20:]
                self.verify(frames, [(z, first), (z+1200, signal(120, 6))], origin=z)

    def test_missing_initial_pts_and_repacketization(self):
        data = signal(12347, 77)
        for z in (-3000, 4012):
            for count in (79, 320, 1600, 12347):
                with self.subTest(z=z, count=count):
                    frames = [Frame(None if i % 3 == 0 else z+i, clip(data, i, i+count))
                              for i in range(0, 12347, count)]
                    self.verify(frames, [(z, data)], origin=z, fmt="vtt")

    def test_silence_crossing_a_hole_is_clipped_before_cutting(self):
        z = 17*S
        a, b = signal(8*S, 9), signal(8*S, 10)
        frames = [Frame(z+S, a), Frame(z+11*S, b)]
        pauses = [(z+4*S, z+14*S)]
        jobs = [(z+S, a[:11*S]), (z+13*S//2, a[11*S:]),
                (z+11*S, b[:3*S]), (z+25*S//2, b[3*S:])]
        self.verify(frames, jobs, replies=["A", "B", "C", "D"], origin=z, pauses=pauses,
                    literal=("1\n00:00:01,000 --> 00:00:04,000\nA\n\n"
                             "2\n00:00:06,500 --> 00:00:09,000\nB\n\n"
                             "3\n00:00:11,000 --> 00:00:12,500\nC\n\n"
                             "4\n00:00:14,000 --> 00:00:19,000\nD\n"))

    def test_pause_preferences_survive_a_shift_and_a_soft_reply(self):
        z = -S
        t = z + S//8
        data = signal(20*S, 121)
        pauses = [(t+i*S, t+(i+2)*S) for i in (3, 10, 17)]
        frames = [Frame(t, data[:2000]), Frame(None, data[2000:])]
        for fmt, cuts in (("srt", [0,4,11,18,20]), ("vtt", [0,4,11,18,20]),
                          ("txt", [0,11,20])):
            with self.subTest(fmt=fmt):
                jobs = [(t+x*S, clip(data, x*S, y*S)) for x,y in zip(cuts,cuts[1:])]
                self.verify(frames, jobs, fmt=fmt, origin=z, pauses=pauses,
                            replies=["quiet " * 28] + ["Next."] * (len(jobs)-1))

    def test_cap_is_measured_from_the_start_of_each_run(self):
        a, b = signal(31*S, 12), signal(7*S, 13)
        frames = [Frame(3*S, a[:17*2*S]), Frame(None, a[17*2*S:]), Frame(40*S, b)]
        jobs = [(3*S, a[:60*S]), (33*S, a[60*S:]), (40*S, b)]
        self.verify(frames, jobs, replies=["One", "  ", "Three"], literal=(
            "1\n00:00:03,000 --> 00:00:33,000\nOne\n\n"
            "2\n00:00:40,000 --> 00:00:47,000\nThree\n"))

    def test_sparse_media_and_rounding(self):
        t = 125*S+8
        a, b = signal(641, 2), signal(1664, 3)
        self.verify([Frame(0, a), Frame(t, b)], [(0, a), (t, b)],
                    replies=["", "Yes"], fmt="vtt",
                    literal="WEBVTT\n\n00:02:05.000 --> 00:02:05.104\nYes\n")

    def test_empty_time_does_not_require_an_audio_buffer(self):
        a, b = signal(2000, 5), signal(2000, 6)

        def peak_at(second):
            items = [(0, a), (second*S, b)]
            frames = [Frame(t, data) for t, data in items]
            tracemalloc.start()
            try:
                self.verify(frames, items)
                return tracemalloc.get_traced_memory()[1]
            finally:
                tracemalloc.stop()

        # Two minutes of zero PCM would use 3.84 MB. Leave ample interpreter slack.
        small = peak_at(5)
        large = peak_at(125)
        self.assertLess(large-small, 1024*1024, "allocated buffers for missing audio")

    def test_no_speech(self):
        self.verify([], [])
        self.verify([Frame(-400, signal(200, 1))], [])
        a, b = signal(130, 2), signal(197, 4)
        self.verify([Frame(0, a), Frame(456, b)], [(0, a), (456, b)], replies=["", " \n\t"])

    def test_generated_packet_histories(self):
        # A scalar specification avoids sharing any frame-splicing logic with repairs.
        for seed in range(64):
            rng = random.Random(71497+seed)
            origin = rng.randint(-3*S, 3*S)
            frames = []
            p = origin + rng.randint(-150, 500)
            for i in range(24):
                n = rng.randint(1, 145)
                pts = rng.choice([None, p, p+rng.choice([1, 17, 1013]),
                                  p-rng.choice([5, 102, 230])])
                frames.append(Frame(pts, rng.randbytes(2*n)))
                p = (pts if pts is not None else p) + n
            jobs = list(by_sample(frames, origin))
            replies = [rng.choice(("", "  OK. ", " Why? ", "终点。")) for _ in jobs]
            for fmt in ("txt", "srt", "vtt"):
                with self.subTest(seed=seed, fmt=fmt):
                    self.verify(frames, jobs, origin=origin, replies=replies, fmt=fmt)


if __name__ == "__main__":
    unittest.main()
