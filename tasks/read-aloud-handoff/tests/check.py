import copy
import sys

sys.path.insert(0, "/app")
from narrator import speak


class Recorder:
    def __init__(self, token=0, fail_at=-1, fault=None, cpu_error=None):
        self.trace = []
        self.token = token
        self.fail_at = fail_at
        self.fault = fault or TimeoutError()
        self.cpu_error = cpu_error
        self.calls = 0
        self.clips = []

    def acquire(self):
        self.trace.append("acquire")
        if isinstance(self.token, Exception):
            raise self.token
        return self.token

    def release(self, handle):
        self.trace.append(("release",handle))

    def render(self, backend, handle, body):
        self.trace.append((backend, handle, copy.deepcopy(body)))
        if backend == "gpu":
            self.calls += 1
            if self.calls == self.fail_at:
                raise self.fault
        elif self.cpu_error:
            raise self.cpu_error
        clip = object()
        self.clips.append(clip)
        return clip


def check(req, rec, trace, error=None):
    saved = copy.deepcopy(req)
    try:
        actual = speak(req, rec)
    except Exception as exc:
        assert exc is error or (error is ValueError and isinstance(exc, ValueError)), repr(exc)
    else:
        assert error is None, "Swallowed an exception"
        assert actual == rec.clips
    assert saved == req
    assert rec.trace == trace, (rec.trace, trace)


def cpu(text, speed=1.25, speaker="bf_emma"):
    return ("cpu", None, dict(model="kokoro",voice=speaker,speed=speed,
                              input=text,response_format="mp3"))


def gpu(text, token, speed=1.25, speaker="serena"):
    return ("gpu", token, dict(model="qwen3-tts",voice=speaker,speed=speed,
                               input=text,response_format="mp3"))


for invalid in (True,False,float("nan"),float("inf"),0.49,2.001,"1.3",None):
    check(dict(chunks=[" "],speed=invalid),Recorder(),[],ValueError)
for bad in (dict(voice="other"),dict(device="cuda")):
    check(dict(chunks=["Text"],**bad),Recorder(),[],ValueError)
check(dict(chunks=[" ",chr(10)]),Recorder(),[])
check(dict(chunks=[]),Recorder(),[])
check(dict(chunks=[" X "],voice="studio"),Recorder(),[cpu("X",0.95,"bf_isabella")])
check(dict(chunks=["X"],device="cpu",speed=2),Recorder(),[cpu("X",2)])
check(dict(chunks=["X"],voice="news"),Recorder(None),["acquire",cpu("X",1.1,"am_echo")])
check(dict(chunks=["X"]),Recorder(TimeoutError()),["acquire",cpu("X")])
fatal = RuntimeError("codec")
check(dict(chunks=["X"]),Recorder(fatal),["acquire"],fatal)
check(dict(chunks=["X","Y"]),Recorder(9,1,fatal),["acquire",gpu("X",9),("release",9)],fatal)
fail = TimeoutError("CPU")
check(dict(chunks=["X","Y"]),Recorder(4,1,cpu_error=fail),
      ["acquire",gpu("X",4),("release",4),cpu("X")],fail)

# Generate a timeout at every chunk position, including no timeout.
for n in range(1,7):
    words = ["Hello" if i % 2 else "Résumé " + str(i) for i in range(n)]
    for k in range(n+1):
        request = dict(chunks=["  "] + [" "+w+" " for w in words],
                       speed=0.5, voice="news", device="auto")
        token = 0 if k % 2 == 0 else "lease-" + str(k)
        trace = ["acquire"] + [gpu(w,token,0.5,"ryan") for w in words[:k+1]]
        trace.append(("release", token))
        trace.extend(cpu(w,0.5,"am_echo") for w in words[k:])
        check(request,Recorder(token,k+1),trace)
check(dict(chunks=["OK"]),Recorder(),["acquire",gpu("OK",0),("release",0)])
check(dict(chunks=["OK"],voice="news"),Recorder(),
      ["acquire",gpu("OK",0,1.1,"ryan"),("release",0)])
