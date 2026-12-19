# The second half of Read Aloud changes voice

My Omarchy desktop has a local speech bridge for Paseo. When GPU Park gets
busy, the first sentence sometimes repeats and the next one sounds wrong.
The standalone CPU narration app must keep its own defaults.

Repair /app/narrator.py and /app/profiles.py. Keep speak(request, transport)
and return a list of audio objects in order. Run python demo.py to reproduce
with a fake device. No downloads, real audio or network calls.

A request has a chunks list of strings and optional voice, speed and device
fields. Trim each chunk and skip blanks. Profiles in profiles.py give the
exact model and speaker IDs for gpu and cpu and a default speed. Default to
the reader profile and auto device. Explicit numeric speed overrides the
profile on BOTH backends. Reject booleans, non-finite values and numbers
outside [0.5, 2.0]. Unknown profiles or devices and invalid speeds raise
ValueError before any calls, including on blank input. Keep inputs and
profile defaults unchanged.

* Devices are auto or cpu. No nonblank chunks means no calls. For auto with
  a GPU profile, acquire once per message. None means busy. Every other
  handle, including 0, is a lease. CPU-only profiles and cpu requests skip
  acquisition.
* transport.render(backend, handle, payload) returns one audio object. Use
  None on CPU. The payload contains exactly model, voice, speed, input and
  response_format ("mp3"). Translate the logical voice on each backend.
* A TimeoutError from acquire or GPU render permits CPU fallback. Keep all
  completed audio. Release a held lease BEFORE retrying the failed chunk.
  Stay on CPU for the rest of that message. Never replay a successful chunk,
  even when identical text appears again.
* Release each acquired handle exactly once, also on errors. Release itself
  succeeds. Propagate all CPU failures and all other exceptions unchanged.
  No retries on CPU. A new message can try the GPU again.
