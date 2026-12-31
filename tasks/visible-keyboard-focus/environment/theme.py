"""Token compiler for the audio output shelf. All palette entries are #RRGGBB."""
import tomllib


def compile_skin(palette, source):
    # During early startup the QML component falls back to built-in tokens.
    # A generated theme arrives later, possibly with per-field overrides.
    controls = {} if source is None else tomllib.loads(source).get("controls", {})

    def stroke(prefix, opacity):
        key = prefix + "-border"
        return {
            "ink": controls.get(key, palette["text"]),
            "alpha": controls.get(key + "-alpha", opacity),
            "width": controls.get(key + "-width", 1),
        }

    skin = {
        "palette": dict(palette),
        "idle": stroke("normal", 0.40),
        "hover": stroke("hover-cursor", 0.25),
    }
    if source is not None:
        skin["focus"] = stroke("focus", 0.25)
    return skin
