#!/bin/bash
set -eu
cat > /app/profiles.py <<'END_FILE'
PROFILES = {
    "reader": {"gpu": ("qwen3-tts", "serena"), "cpu": ("kokoro", "bf_emma"), "speed": 1.25},
    "news": {"gpu": ("qwen3-tts", "ryan"), "cpu": ("kokoro", "am_echo"), "speed": 1.1},
    "studio": {"cpu": ("kokoro", "bf_isabella"), "speed": 0.95},
}


def payload(profile, backend, text, speed):
    model, voice = profile[backend]
    return dict(model=model, voice=voice, input=text,
                response_format="mp3", speed=speed)
END_FILE
cat > /app/narrator.py <<'END_FILE'
from profiles import PROFILES, payload


def speak(request, transport):
    device = request.get("device", "auto")
    name = request.get("voice", "reader")
    if device not in ("auto", "cpu") or not isinstance(name, str) or name not in PROFILES:
        raise ValueError("Invalid speech selection")
    profile = PROFILES[name]
    speed = request.get("speed", profile["speed"])
    if type(speed) not in (float, int) or not 0.5 <= speed <= 2:
        raise ValueError("Invalid tempo")

    chunks = [text.strip() for text in request["chunks"] if text.strip()]
    audio = []
    if chunks and device == "auto" and "gpu" in profile:
        try:
            lease = transport.acquire()
        except TimeoutError:
            lease = None
        if lease is not None:
            try:
                for text in chunks:
                    body = payload(profile, "gpu", text, speed)
                    try:
                        clip = transport.render("gpu", lease, body)
                    except TimeoutError:
                        break
                    audio.append(clip)
            finally:
                transport.release(lease)
    for text in chunks[len(audio):]:
        body = payload(profile, "cpu", text, speed)
        audio.append(transport.render("cpu", None, body))
    return audio
END_FILE
