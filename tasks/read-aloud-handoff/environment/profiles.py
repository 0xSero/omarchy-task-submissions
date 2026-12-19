PROFILES = {
    "reader": {"gpu": ("qwen3-tts", "serena"), "cpu": ("kokoro", "bf_emma"), "speed": 1.25},
    "news": {"gpu": ("qwen3-tts", "ryan"), "cpu": ("kokoro", "am_echo"), "speed": 1.1},
    "studio": {"cpu": ("kokoro", "bf_isabella"), "speed": 0.95},
}


def payload(profile, backend, text, speed):
    model, voice = profile.get("gpu", profile["cpu"])
    return dict(model=model, voice=voice, input=text,
                response_format="mp3", speed=profile["speed"])
