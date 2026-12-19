#!/usr/bin/env python3
"""Headless stand-in for the Quickshell process that runs the Omarchy shell.

There is no Wayland session or Qt in this image, so this program models the
part of Quickshell/QML that decides what the bar looks like:

* the shell host reads ~/.config/omarchy/shell.json and loads the bar option
  named by `bar.id` (an installed plugin with the "bar" kind) or the stock
  `omarchy.bar`;
* QML documents are parsed, every object type is resolved through the
  document's imports (the document's own directory is an implicit import,
  `qs.*` maps to folders of /usr/share/omarchy/shell, "dir" imports are
  relative), local component files are loaded recursively, and required
  properties must be initialised. Any failure puts the bar Loader into the
  Error state and the host falls back to the stock bar, as shell.qml does;
* single-line bindings that name an object which does not exist produce a
  ReferenceError warning;
* the bar's JavaScript (functions, property initialisers, change handlers)
  runs in node with QML-like scoping. Objects created from QML types only
  accept the properties their QML file declares: writing anything else throws
  `Cannot assign to non-existent property`, as on a real QObject;
* third-party bar widgets from the layout get a PluginBarApi from the active
  bar, then the TopStats widget is hovered and the bar's tooltip label is
  rendered according to its `textFormat`.

Output: the usual log at $XDG_RUNTIME_DIR/quickshell/by-id/<id>/log.log and
a description of what would be on screen in scene.json next to it.
"""

import bisect
import datetime
import json
import os
import re
import subprocess
import sys
from pathlib import Path

HOME = Path(os.environ.get("HOME") or "/home/demo")
STOCK = Path(os.environ.get("OMARCHY_SHELL_DIR", "/usr/share/omarchy/shell"))
USER_PLUGINS = HOME / ".config/omarchy/plugins"
SHELL_JSON = HOME / ".config/omarchy/shell.json"
RUNTIME = Path(os.environ.get("XDG_RUNTIME_DIR") or "/run/user/1000")
SHELL_ID = "8f3k2q1xd"
OUT_DIR = RUNTIME / "quickshell" / "by-id" / SHELL_ID
HARNESS = Path(__file__).with_name("harness.js")
DEFAULT_BAR = "omarchy.bar"

_QTQML = {"QtObject", "Component", "Connections", "Timer", "Binding", "Instantiator", "LoggingCategory"}
_QTQUICK = _QTQML | {
    "Item", "Rectangle", "Text", "TextInput", "TextEdit", "Image", "AnimatedImage", "BorderImage",
    "MouseArea", "WheelHandler", "HoverHandler", "TapHandler", "DragHandler", "PointHandler",
    "Row", "Column", "Grid", "Flow", "Repeater", "Loader", "Flickable", "ListView", "GridView",
    "PathView", "Behavior", "NumberAnimation", "ColorAnimation", "PropertyAnimation",
    "SequentialAnimation", "ParallelAnimation", "PauseAnimation", "ScriptAction", "SmoothedAnimation",
    "SpringAnimation", "RotationAnimation", "Canvas", "FontMetrics", "TextMetrics", "ListModel",
    "ListElement", "Translate", "Scale", "Rotation", "Gradient", "GradientStop", "State",
    "Transition", "PropertyChanges", "Keys", "FocusScope", "ShaderEffect", "ShaderEffectSource",
    "Shortcut", "DropArea", "Window",
}
MODULES = {
    "QtQml": _QTQML,
    "QtQml.Models": {"ListModel", "ListElement", "ObjectModel", "DelegateModel", "DelegateModelGroup"},
    "QtQuick": _QTQUICK,
    "QtQuick.Layouts": {"RowLayout", "ColumnLayout", "GridLayout", "StackLayout", "Layout"},
    "QtQuick.Effects": {"MultiEffect", "RectangularShadow"},
    "QtQuick.Shapes": {"Shape", "ShapePath", "PathLine", "PathArc", "PathQuad", "PathCubic"},
    "QtQuick.Controls": {"Button", "Label", "Popup", "ToolTip", "ScrollView", "ScrollBar", "Slider", "Switch"},
    "Quickshell": {
        "ShellRoot", "Scope", "PanelWindow", "PopupWindow", "FloatingWindow", "Variants", "LazyLoader",
        "Region", "PersistentProperties", "SystemClock", "ObjectModel", "Singleton", "Retainable",
        "QsWindow", "BoundComponent", "ElapsedTimer",
    },
    "Quickshell.Io": {"Process", "FileView", "FileViewAdapter", "JsonAdapter", "JsonObject", "SplitParser",
                      "StdioCollector", "Socket", "SocketServer", "IpcHandler", "DataStreamParser"},
    "Quickshell.Wayland": {"WlrLayershell", "ScreencopyView", "WlSessionLock", "WlSessionLockSurface",
                           "IdleInhibitor", "IdleMonitor"},
    "Quickshell.Hyprland": {"HyprlandFocusGrab", "GlobalShortcut", "HyprlandWindow"},
    "Quickshell.Widgets": {"IconImage", "ClippingRectangle", "ClippingWrapperRectangle", "WrapperItem",
                           "WrapperRectangle", "WrapperMouseArea", "MarginWrapperManager"},
    "Quickshell.Services.SystemTray": {"SystemTray"},
    "Quickshell.Services.Pipewire": {"PwObjectTracker", "PwNodeLinkTracker"},
    "Quickshell.Services.Mpris": set(),
    "Quickshell.Services.UPower": set(),
    "Quickshell.Services.Notifications": {"NotificationServer"},
}

# Names a binding may dereference without declaring them in the document.
JS_GLOBALS = {
    "parent", "root", "modelData", "model", "index", "console", "mouse", "wheel", "event", "drag",
    "this", "JSON", "Math", "String", "Number", "Object", "Array", "Date", "Boolean", "RegExp",
    "Promise", "Symbol", "Infinity", "NaN", "undefined", "null", "true", "false", "qsTr",
    "anchors", "font", "screen", "contentItem", "border", "margins", "anchor", "data", "children",
    "window", "palette", "layer", "implicitWidth", "implicitHeight", "width", "height", "x", "y",
    "text", "color", "visible", "opacity", "item", "status", "source", "rect", "Layout", "edges",
    "gravity", "keys", "transform", "state", "states", "transitions", "focus", "activeFocus",
    "containsMouse", "pressed", "hovered", "progress", "running", "count", "currentIndex",
    "currentItem", "values", "value", "key", "name", "id",
}


class LoadError(Exception):
    def __init__(self, path, line, col, message):
        super().__init__(message)
        self.path, self.line, self.col, self.message = path, line, col, message

    def render(self):
        return f"qs://{self.path}:{self.line}:{self.col}: {self.message}"


# --------------------------------------------------------------- lexing

def mask(src):
    """Blank comments, string bodies and regex bodies; keep length/newlines."""
    out = list(src)
    n = len(src)
    i = 0
    prev = ""

    def blank(a, b):
        for k in range(a, min(b, n)):
            if out[k] != "\n":
                out[k] = " "

    while i < n:
        c = src[i]
        if c == "/" and src.startswith("//", i):
            j = src.find("\n", i)
            j = n if j < 0 else j
            blank(i, j)
            i = j
            continue
        if c == "/" and src.startswith("/*", i):
            j = src.find("*/", i + 2)
            j = n if j < 0 else j + 2
            blank(i, j)
            i = j
            continue
        if c in "\"'`":
            j = i + 1
            while j < n and src[j] != c:
                if src[j] == "\\":
                    j += 2
                    continue
                if src[j] == "\n" and c != "`":
                    break
                j += 1
            blank(i + 1, j)
            i = j + 1
            prev = c
            continue
        if c == "/" and (prev == "" or prev in "(,=:[!&|?{};+-*%<>~^"):
            j = i + 1
            in_class = False
            while j < n and src[j] != "\n":
                ch = src[j]
                if ch == "\\":
                    j += 2
                    continue
                if ch == "[":
                    in_class = True
                elif ch == "]":
                    in_class = False
                elif ch == "/" and not in_class:
                    break
                j += 1
            blank(i + 1, j)
            i = j + 1
            while i < n and src[i].isalpha():
                i += 1
            prev = "/"
            continue
        if not c.isspace():
            prev = c
        i += 1
    return "".join(out)


class Doc:
    """A parsed QML document."""

    def __init__(self, path):
        self.path = Path(path)
        self.src = self.path.read_text(encoding="utf-8")
        self.m = mask(self.src)
        self.line_starts = [0] + [k + 1 for k, ch in enumerate(self.src) if ch == "\n"]
        self.imports = []
        self.ids = {}
        self.inline = {}
        self.root = None
        self.all_props = set()
        self.parse()

    # positions
    def lc(self, pos):
        line = bisect.bisect_right(self.line_starts, pos)
        return line, pos - self.line_starts[line - 1] + 1

    def err(self, pos, message):
        line, col = self.lc(pos)
        return LoadError(str(self.path), line, col, message)

    # scanning helpers
    def ws(self, pos, newlines=True):
        m = self.m
        while pos < len(m) and (m[pos] in " \t\r" or (newlines and m[pos] in "\n;")):
            pos += 1
        return pos

    def word(self, pos):
        mt = re.compile(r"[A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)*").match(self.m, pos)
        return (mt.group(0), mt.end()) if mt else (None, pos)

    def match_bracket(self, pos):
        pairs = {"{": "}", "(": ")", "[": "]"}
        stack = []
        m = self.m
        i = pos
        while i < len(m):
            ch = m[i]
            if ch in pairs:
                stack.append(pairs[ch])
            elif ch in ")]}":
                if not stack or stack.pop() != ch:
                    raise self.err(i, f"Unexpected token `{ch}'")
                if not stack:
                    return i + 1
            i += 1
        raise self.err(pos, "Expected token `" + pairs.get(m[pos], "}") + "'")

    # grammar
    def parse(self):
        m = self.m
        pos = 0
        while True:
            pos = self.ws(pos)
            if m.startswith("import", pos) or m.startswith("pragma", pos) or m.startswith(".pragma", pos):
                end = m.find("\n", pos)
                end = len(m) if end < 0 else end
                if m.startswith("import", pos):
                    self.parse_import(pos, end)
                pos = end
                continue
            break
        typ, after = self.word(pos)
        if not typ:
            raise self.err(pos, "Expected a QML object")
        brace = self.ws(after)
        if brace >= len(m) or m[brace] != "{":
            raise self.err(brace, "Expected token `{'")
        self.root, end = self.parse_object(typ, pos, brace)
        rest = self.ws(end)
        if rest < len(m):
            raise self.err(rest, "Unexpected token after the root object")

    def parse_import(self, pos, end):
        raw = self.src[pos:end].strip()
        line, _ = self.lc(pos)
        mt = re.match(r'import\s+"([^"]+)"(?:\s+as\s+(\w+))?', raw)
        if mt:
            target = mt.group(1)
            kind = "js" if target.endswith(".js") else "dir"
            self.imports.append({"kind": kind, "target": target, "alias": mt.group(2), "line": line})
            return
        mt = re.match(r"import\s+([\w.]+)(?:\s+[\d.]+)?(?:\s+as\s+(\w+))?", raw)
        if not mt:
            raise self.err(pos, "Syntax error in import")
        self.imports.append({"kind": "module", "target": mt.group(1), "alias": mt.group(2), "line": line})

    def new_node(self, typ, pos):
        line, col = self.lc(pos)
        return {"type": typ, "pos": pos, "line": line, "col": col, "id": None, "props": [],
                "bindings": [], "handlers": [], "functions": [], "children": [], "component": None}

    def parse_object(self, typ, pos, brace):
        node = self.new_node(typ, pos)
        end = self.parse_body(node, brace + 1)
        return node, end

    def parse_body(self, node, pos):
        m = self.m
        while True:
            pos = self.ws(pos)
            if pos >= len(m):
                raise self.err(node["pos"], "Expected token `}'")
            if m[pos] == "}":
                return pos + 1
            if m[pos] == ",":
                pos += 1
                continue
            w, after = self.word(pos)
            if not w:
                raise self.err(pos, f"Unexpected token `{m[pos]}'")
            if w in ("readonly", "required", "default", "property"):
                pos = self.parse_property(node, pos)
            elif w == "signal":
                nxt = self.ws(after, newlines=False)
                _, nxt = self.word(nxt)
                nxt = self.ws(nxt, newlines=False)
                pos = self.match_bracket(nxt) if nxt < len(m) and m[nxt] == "(" else nxt
            elif w == "function":
                pos = self.parse_function(node, pos, after)
            elif w == "enum":
                b = self.ws(after)
                _, b = self.word(b)
                b = self.ws(b)
                pos = self.match_bracket(b)
            elif w == "component":
                nm, a2 = self.word(self.ws(after, newlines=False))
                colon = self.ws(a2, newlines=False)
                if not nm or m[colon] != ":":
                    raise self.err(pos, "Expected token `:'")
                base_pos = self.ws(colon + 1, newlines=False)
                base, a3 = self.word(base_pos)
                brace = self.ws(a3)
                if not base or m[brace] != "{":
                    raise self.err(base_pos, "Expected token `{'")
                child, pos = self.parse_object(base, base_pos, brace)
                child["inline_name"] = nm
                self.inline[nm] = child
                node["children"].append(child)
            else:
                nxt = self.ws(after, newlines=False)
                last = w.split(".")[-1]
                if nxt < len(m) and m[nxt] == "{":
                    if last[:1].isupper():
                        child, pos = self.parse_object(w, pos, nxt)
                        node["children"].append(child)
                    else:
                        child, pos = self.parse_object(None, pos, nxt)
                        child["group"] = w
                        node["children"].append(child)
                elif m.startswith("on", nxt) and last[:1].isupper() and re.match(r"on\s+[\w.]+\s*\{", m[nxt:nxt + 200]):
                    brace = m.index("{", nxt)
                    child, pos = self.parse_object(w, pos, brace)
                    node["children"].append(child)
                elif nxt < len(m) and m[nxt] == ":":
                    pos = self.parse_assignment(node, w, pos, nxt + 1)
                else:
                    raise self.err(pos, f"Unexpected token `{w}'")

    def parse_property(self, node, pos):
        m = self.m
        flags = set()
        while True:
            w, after = self.word(pos)
            if w in ("readonly", "required", "default"):
                flags.add(w)
                pos = self.ws(after, newlines=False)
                continue
            if w != "property":
                raise self.err(pos, "Expected token `property'")
            break
        pos = self.ws(after, newlines=False)
        mt = re.compile(r"[\w.]+(?:\s*<\s*[\w.]+\s*>)?").match(m, pos)
        if not mt:
            raise self.err(pos, "Expected a property type")
        ptype = re.sub(r"\s+", "", mt.group(0))
        pos = self.ws(mt.end(), newlines=False)
        name, after = self.word(pos)
        if not name:
            raise self.err(pos, "Expected a property name")
        prop = {"name": name, "type": ptype, "readonly": "readonly" in flags,
                "required": "required" in flags, "init": None, "line": self.lc(pos)[0]}
        node["props"].append(prop)
        self.all_props.add(name)
        nxt = self.ws(after, newlines=False)
        if nxt < len(m) and m[nxt] == ":":
            start, end, obj = self.parse_value(nxt + 1)
            if obj is not None:
                node["children"].append(obj)
            else:
                prop["init"] = (start, end)
            return end
        return nxt

    def parse_function(self, node, pos, after):
        m = self.m
        p = self.ws(after, newlines=False)
        name, p = self.word(p)
        p = self.ws(p, newlines=False)
        if not name or m[p] != "(":
            raise self.err(pos, "Expected token `('")
        pe = self.match_bracket(p)
        b = self.ws(pe)
        if m[b] != "{":
            raise self.err(b, "Expected token `{'")
        end = self.match_bracket(b)
        line, col = self.lc(pos)
        node["functions"].append({"name": name, "start": pos, "end": end, "line": line, "col": col})
        return end

    def parse_assignment(self, node, name, pos, vpos):
        start, end, obj = self.parse_value(vpos)
        if obj is not None:
            obj["assigned_to"] = name
            node["children"].append(obj)
            return end
        if name == "id":
            ident = self.src[start:end].strip()
            if not re.fullmatch(r"[a-z_]\w*", ident):
                raise self.err(start, "Invalid id")
            node["id"] = ident
            self.ids[ident] = node
            return end
        last = name.split(".")[-1]
        entry = (name, start, end)
        if re.fullmatch(r"on[A-Z]\w*", last):
            node["handlers"].append(entry)
        else:
            node["bindings"].append(entry)
        return end

    def parse_value(self, pos):
        """Return (start, end, object_node_or_None)."""
        m = self.m
        pos = self.ws(pos, newlines=False)
        mt = re.compile(r"([A-Z][\w]*(?:\.[A-Z][\w]*)*)\s*\{").match(m, pos)
        if mt:
            brace = mt.end() - 1
            obj, end = self.parse_object(mt.group(1), pos, brace)
            return pos, end, obj
        if pos < len(m) and m[pos] == "{":
            end = self.match_bracket(pos)
            return pos, end, None
        if pos < len(m) and m[pos] == "[":
            inner = self.ws(pos + 1)
            if re.compile(r"[A-Z][\w.]*\s*\{").match(m, inner):
                holder = self.new_node(None, pos)
                p = pos + 1
                while True:
                    p = self.ws(p)
                    if m[p] == "]":
                        return pos, p + 1, holder
                    if m[p] == ",":
                        p += 1
                        continue
                    mt2 = re.compile(r"([A-Z][\w.]*)\s*\{").match(m, p)
                    if not mt2:
                        raise self.err(p, "Expected a QML object")
                    child, p = self.parse_object(mt2.group(1), p, mt2.end() - 1)
                    holder["children"].append(child)
        # plain JavaScript expression
        i = pos
        depth = 0
        while i < len(m):
            ch = m[i]
            if ch in "([{":
                depth += 1
            elif ch in ")]}":
                if depth == 0:
                    break
                depth -= 1
            elif depth == 0 and ch in ";":
                break
            elif depth == 0 and ch == "\n":
                prev_line = m[pos:i].rstrip()
                nxt = self.ws(i)
                if prev_line and prev_line[-1] in "?:&|+-*/,(=!<>%" and not prev_line.endswith("++") \
                        and not prev_line.endswith("--"):
                    i += 1
                    continue
                if nxt < len(m) and (m[nxt] in "?:.+*/%" or m.startswith("&&", nxt) or m.startswith("||", nxt)):
                    i += 1
                    continue
                break
            i += 1
        if depth:
            raise self.err(pos, "Expected token `)'")
        end = i
        if not m[pos:end].strip():
            raise self.err(pos, "Expected an expression")
        return pos, end, None

    # walking
    def nodes(self, node=None):
        node = node or self.root
        yield node
        for child in node["children"]:
            yield from self.nodes(child)

    def text(self, span):
        return self.src[span[0]:span[1]]


# --------------------------------------------------------------- loading

class Loader:
    def __init__(self, log):
        self.log = log
        self.docs = {}

    def qmldir_types(self, folder):
        qmldir = folder / "qmldir"
        types = {}
        if qmldir.is_file():
            for raw in qmldir.read_text().splitlines():
                parts = raw.split()
                if not parts or parts[0] in ("module", "plugin", "depends", "import", "#"):
                    continue
                singleton = parts[0] == "singleton"
                if singleton:
                    parts = parts[1:]
                if len(parts) >= 3 and parts[2].endswith(".qml"):
                    f = folder / parts[2]
                    if f.is_file():
                        types[parts[0]] = ("singleton" if singleton else "file", f)
        else:
            for f in sorted(folder.glob("*.qml")):
                if f.stem[:1].isupper():
                    types[f.stem] = ("file", f)
        return types

    def namespace(self, doc):
        """Resolve the document's imports into {name: descriptor} and aliases."""
        unq = {}
        aliases = {}
        # The document's own folder is imported implicitly, at lowest precedence.
        for f in sorted(doc.path.parent.glob("*.qml")):
            if f.stem[:1].isupper() and f != doc.path:
                unq[f.stem] = ("file", f)
        for imp in doc.imports:
            pos = doc.line_starts[imp["line"] - 1]
            if imp["kind"] == "js":
                f = (doc.path.parent / imp["target"]).resolve()
                if not f.is_file():
                    raise doc.err(pos, f"Script qs://{f} unavailable")
                continue
            if imp["kind"] == "dir":
                folder = (doc.path.parent / imp["target"]).resolve()
                if not folder.is_dir():
                    raise doc.err(pos, f'"{imp["target"]}": no such directory')
                types = self.qmldir_types(folder)
            else:
                target = imp["target"]
                if target.startswith("qs."):
                    folder = STOCK.joinpath(*target.split(".")[1:])
                    if not folder.is_dir():
                        raise doc.err(pos, f'module "{target}" is not installed')
                    types = self.qmldir_types(folder)
                elif target in MODULES:
                    types = {t: ("builtin", target) for t in MODULES[target]}
                else:
                    raise doc.err(pos, f'module "{target}" is not installed')
            if imp["alias"]:
                aliases[imp["alias"]] = types
            else:
                unq.update(types)
        for nm, node in doc.inline.items():
            unq[nm] = ("inline", node)
        return unq, aliases

    def load(self, path, stack=()):
        path = Path(path).resolve()
        if path in self.docs:
            return self.docs[path]
        if path in stack:
            raise LoadError(str(path), 1, 1, "Cyclic component reference")
        if not path.is_file():
            raise LoadError(str(path), 1, 1, "No such file or directory")
        doc = Doc(path)
        doc.resolved = {}
        unq, aliases = self.namespace(doc)

        def resolve(typ):
            if "." in typ:
                head, tail = typ.split(".", 1)
                if head in aliases:
                    return aliases[head].get(tail)
                return None
            return unq.get(typ)

        def check(node, in_component=False):
            typ = node["type"]
            if typ is not None:
                desc = resolve(typ)
                if desc is None or desc[0] == "singleton":
                    raise LoadError(str(path), node["line"], node["col"], f"{typ} is not a type")
                node["desc"] = desc
                if desc[0] == "file":
                    try:
                        sub = self.load(desc[1], stack + (path,))
                    except LoadError as exc:
                        self.log.warn(exc.render())
                        raise LoadError(str(path), node["line"], node["col"], f"Type {typ} unavailable")
                    if not in_component and not str(desc[1]).startswith(str(STOCK)):
                        given = {b[0] for b in node["bindings"]} | {p["name"] for p in node["props"]}
                        for prop in sub.root["props"]:
                            if prop["required"] and prop["name"] not in given:
                                raise LoadError(str(path), node["line"], node["col"],
                                                f"Required property {prop['name']} was not initialized")
            child_in_component = in_component or typ == "Component" or node.get("assigned_to") == "delegate"
            for child in node["children"]:
                check(child, child_in_component)

        check(doc.root)
        self.docs[path] = doc
        return doc

    def reference_warnings(self, doc):
        known = set(doc.ids) | JS_GLOBALS | doc.all_props
        for node in doc.nodes():
            for p in node["props"]:
                known.add(p["name"])
        out = []
        for node in doc.nodes():
            spans = [(b[1], b[2]) for b in node["bindings"]] + [p["init"] for p in node["props"] if p["init"]]
            for start, end in spans:
                expr = doc.m[start:end]
                if "function" in expr or "=>" in expr:
                    continue
                for mt in re.finditer(r"(?<![\w$.])([a-z_$][\w$]*)\s*\.", expr):
                    name = mt.group(1)
                    if name in known:
                        continue
                    line, col = doc.lc(start + mt.start(1))
                    out.append(f"qs://{doc.path}:{line}:{col}: ReferenceError: {name} is not defined")
        return out


# --------------------------------------------------------------- JS spec

def doc_spec(loader, doc):
    """Describe a document's root object for the JS harness."""
    root = doc.root
    spec = {"file": str(doc.path), "props": [], "functions": [], "handlers": [], "ids": {}, "base": root["type"]}
    desc = root.get("desc")
    if desc and desc[0] == "file":
        spec["baseSpec"] = doc_spec(loader, loader.docs[Path(desc[1]).resolve()])
    for p in root["props"]:
        init = None
        if p["init"]:
            s, e = p["init"]
            line, col = doc.lc(s)
            init = {"text": doc.src[s:e], "line": line, "col": col}
        spec["props"].append({"name": p["name"], "type": p["type"], "readonly": p["readonly"],
                              "required": p["required"], "init": init})
    for f in root["functions"]:
        spec["functions"].append({"name": f["name"], "text": doc.src[f["start"]:f["end"]],
                                  "line": f["line"], "col": f["col"]})
    spec["bindings"] = []
    for name, s, e in root["bindings"]:
        line, col = doc.lc(s)
        spec["bindings"].append({"name": name, "text": doc.src[s:e], "line": line, "col": col})
    for name, s, e in root["handlers"]:
        line, col = doc.lc(s)
        spec["handlers"].append({"name": name, "text": doc.src[s:e], "line": line, "col": col})
    for ident, node in doc.ids.items():
        entry = {"kind": "object", "type": node["type"]}
        if node is root:
            entry = {"kind": "root"}
        elif node["type"] == "Component":
            kids = [c for c in node["children"] if c.get("type")]
            if kids and kids[0].get("desc", ("",))[0] == "file":
                entry = {"kind": "component", "spec": doc_spec(loader, loader.docs[Path(kids[0]["desc"][1]).resolve()])}
        spec["ids"][ident] = entry
    label = doc.ids.get("tooltipLabel")
    if label:
        tl = {}
        for name, s, e in label["bindings"]:
            if name in ("textFormat", "text"):
                line, col = doc.lc(s)
                tl[name] = {"text": doc.src[s:e], "line": line, "col": col}
        spec["tooltipLabel"] = tl
    return spec


def widget_plugins(layout):
    out = []
    for section in ("left", "center", "right"):
        for entry in (layout or {}).get(section, []) or []:
            pid = entry.get("id") if isinstance(entry, dict) else str(entry)
            manifest = USER_PLUGINS / str(pid) / "manifest.json"
            try:
                data = json.loads(manifest.read_text())
            except (OSError, ValueError):
                continue
            if "bar-widget" in data.get("kinds", []):
                out.append({"id": pid, "settings": entry if isinstance(entry, dict) else {},
                            "file": str(manifest.parent / data.get("entryPoints", {}).get("barWidget", "BarWidget.qml"))})
    return out


# --------------------------------------------------------------- main

class Log:
    def __init__(self):
        self.lines = []
        self.t = datetime.datetime(2026, 12, 17, 7, 31, 2)

    def _emit(self, level, msg):
        self.t += datetime.timedelta(milliseconds=7)
        stamp = self.t.strftime("%Y-%m-%d %H:%M:%S.") + f"{self.t.microsecond // 1000:03d}"
        self.lines.append(f"{stamp} {level:>5}{msg}")

    def info(self, msg):
        self._emit("INFO", ": " + msg)

    def warn(self, msg, scene=True):
        self._emit("WARN", (" scene: " if scene else ": ") + msg)


def find_bar(bar_id):
    if bar_id == DEFAULT_BAR:
        return STOCK / "plugins/bar/Bar.qml", json.loads((STOCK / "plugins/bar/manifest.json").read_text())
    for manifest in sorted(USER_PLUGINS.glob("*/manifest.json")):
        try:
            data = json.loads(manifest.read_text())
        except ValueError:
            continue
        if data.get("id") == bar_id and "bar" in data.get("kinds", []):
            entry = data.get("entryPoints", {}).get("bar")
            if entry:
                return manifest.parent / entry, data
    return None, None


def main():
    log = Log()
    log.info('Launching config: "/usr/share/omarchy/shell/shell.qml"')
    log.info(f'Shell ID: "{SHELL_ID}" Path ID "{SHELL_ID}"')
    log.info("Configuration Loaded")
    try:
        config = json.loads(SHELL_JSON.read_text())
    except (OSError, ValueError) as exc:
        log.warn(f"shell.json unreadable ({exc}); using defaults", scene=False)
        config = {}
    bar_cfg = config.get("bar") or {}
    configured = str(bar_cfg.get("id") or DEFAULT_BAR)
    loader = Loader(log)

    active = configured
    doc = None
    fell_back = False

    def fall_back(message):
        log.warn(message)
        log.warn(f"bar option {configured} failed to load, falling back to {DEFAULT_BAR}", scene=False)

    if configured != DEFAULT_BAR:
        path, _manifest = find_bar(configured)
        try:
            if path is None:
                raise LoadError(str(USER_PLUGINS / configured), 1, 1, "bar option is not installed")
            doc = loader.load(path)
        except LoadError as exc:
            fall_back(exc.render())
            active, doc, fell_back = DEFAULT_BAR, None, True

    widgets = widget_plugins(bar_cfg.get("layout"))
    widget_specs = {}
    for w in widgets:
        try:
            widget_specs[w["id"]] = doc_spec(loader, loader.load(w["file"]))
        except LoadError as exc:
            log.warn(exc.render())
            log.warn(f"bar widget {w['id']} failed to load", scene=False)

    while True:
        if doc is None:
            doc = loader.load(STOCK / "plugins/bar/Bar.qml")
        payload = {
            "bar": doc_spec(loader, doc),
            "barConfig": bar_cfg,
            "widgets": [dict(w, spec=widget_specs.get(w["id"])) for w in widgets],
            "hover": "io.github.kaplanhalil.topstats",
            "plainTooltip": "Next alarm 07:30\nRepeats Mon-Fri",
        }
        proc = subprocess.run(["node", str(HARNESS)], input=json.dumps(payload), capture_output=True,
                              text=True, timeout=60)
        if proc.returncode != 0:
            tail = proc.stderr.strip().splitlines()[-1] if proc.stderr.strip() else "unknown error"
            log.warn("javascript engine error: " + tail, scene=False)
            result = {"log": [], "apis": {}, "tooltip": None, "plainTooltip": None, "rootProps": []}
            break
        result = json.loads(proc.stdout)
        if "syntaxError" in result and active != DEFAULT_BAR:
            fall_back(result["syntaxError"])
            active, doc, fell_back = DEFAULT_BAR, None, True
            continue
        break

    for msg in loader.reference_warnings(doc):
        log.warn(msg)
    for msg in result.get("log", []):
        log.warn(msg)

    scene = {
        "configuredBar": configured,
        "activeBar": active,
        "fellBack": fell_back,
        "barFile": str(doc.path),
        "barRootProperties": result.get("rootProps", []),
        "widgetApis": result.get("apis", {}),
        "hoverTooltip": result.get("tooltip"),
        "plainTooltip": result.get("plainTooltip"),
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "log.log").write_text("\n".join(log.lines) + "\n")
    (OUT_DIR / "scene.json").write_text(json.dumps(scene, indent=2, ensure_ascii=False) + "\n")
    if "-q" not in sys.argv:
        print(f"shell restarted: bar {active}" + (f" (configured {configured})" if fell_back else ""))
        print(f"log:   {OUT_DIR / 'log.log'}")
        print(f"scene: {OUT_DIR / 'scene.json'}")


if __name__ == "__main__":
    main()
