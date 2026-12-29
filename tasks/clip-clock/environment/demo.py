"""80 decoder frames from a twelve-second synthetic clock layout."""
from captions import Frame
from transcribe import transcribe


def packets():
    # 100 ms frames from a constant 0.25 input. No packets from 6 to 8 seconds.
    for i in range(20, 120):
        if not 60 <= i < 80:
            yield Frame(i * 1600, b"\x00\x20" * 1600)


def main():
    replies = iter(("Ready?", "Go!"))

    def recognize(pcm):
        print(f"Model request: {len(pcm) // 2} samples")
        return next(replies, "Unexpected request")

    print(transcribe(packets(), [], recognize, "srt"), end="")


if __name__ == "__main__":
    main()
