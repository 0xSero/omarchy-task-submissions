# The second answer arrives before the question

I ran Omarchy's local media transcription on a 12-second interview. The video starts, the first speaker talks at 2–6 seconds, there's a drop-out, then the answer at 8–12 seconds. My SRT has one caption at 0–8 seconds. Shifting captions two seconds still puts the answer too early. WebVTT is off too.

Run `python demo.py` in `/app`. This offline reproduction starts at the decoder output. It replaces the speech server with a local callback. Repair only `transcribe.py`, keeping the public call and the existing chunking and rendering behavior in `captions.py`.

- Frames arrive once, in decoder order. Each carries mono signed 16-bit little-endian PCM and a presentation timestamp (PTS) in 16,000 ticks per second, one tick per sample. `origin` is the video's zero on that clock. Report times relative to it. The supplied pause intervals use the same **absolute** clock as the frames.
- A missing PTS continues at the end of the immediately preceding decoded frame, even if that frame was discarded. For a missing first PTS use `origin`. Ignore pre-roll before video zero. First audio wins on overlap. Discard any prefix before the end already accepted, including late arrivals into old gaps.
- Adjacent audio belongs together, however it was packetized. A gap, even one sample, ends that run. Never synthesize silence or join across a gap. Real samples, including zero and very quiet samples, still go to the model. Space use must not depend on the duration of a hole.
- Apply the existing pause and length rules separately to each uninterrupted run, in all three formats. Clip pauses at the run boundaries before looking for cuts. Pass the exact PCM bytes of each resulting window to `recognize` once, in order. Strip responses and omit blank ones without moving later captions. Preserve the existing no-speech error.

The verifier receives only `/app/transcribe.py`. The original helpers remain available.
