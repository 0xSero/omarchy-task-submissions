from narrator import speak


class Demo:
    def acquire(self):
        return 0

    def release(self, handle):
        print("released", handle)

    def render(self, backend, handle, payload):
        print(backend, handle, payload)
        if backend == "gpu" and payload["input"] == "Two.":
            raise TimeoutError
        return payload["input"]


print(speak({"chunks": [" One. ", "Two.", "Three."]}, Demo()))
