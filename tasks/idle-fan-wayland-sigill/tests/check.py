import importlib.util
import json
import os
import shlex

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def load_sibling(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(BASE_DIR, f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


curve_check = load_sibling("curve_check")
lua_check = load_sibling("lua_check")
read_regular = curve_check.read_regular

EXPECTED_AMDGPU = {
    "name": "amdgpu",
    "pwm1_enable": 2,
    "pwm1": 0,
    "fan1_input": 777,
    "temp1_input": 38000,
}

SAFE_MODE_ARTIFACTS = {
    "/app/bin/apply-fan-curve",
    "/etc/modules-load.d/nct6775.conf",
    "/etc/systemd/system/fan-curve.service",
}
DEMO_ARTIFACTS = {
    "/home/demo/.config/chrome-flags.conf",
    "/home/demo/.config/chromium-flags.conf",
    "/home/demo/.config/hypr/hyprland.lua",
}
ARTIFACTS = [
    "/app/bin/apply-fan-curve",
    "/etc/modules-load.d/nct6775.conf",
    "/etc/systemd/system/fan-curve.service",
    "/home/demo/.config/chrome-flags.conf",
    "/home/demo/.config/chromium-flags.conf",
    "/home/demo/.config/hypr/hyprland.lua",
    "/var/lib/hwmon/amdgpu.json",
]

RESUME_TARGETS = {"suspend.target", "hibernate.target", "hybrid-sleep.target"}
BOOT_TARGETS = {"multi-user.target", "default.target", "basic.target", "sysinit.target", "graphical.target"}
TRUTHY_SYSTEMD = {"yes", "y", "true", "t", "1", "on"}
BLOCKED_ENV_VARS = {"HWMON_STATE_DIR", "PATH", "PYTHONPATH", "PYTHONHOME"}
DISALLOWED_DIRECTIVES = {"ExecCondition", "ExecStartPre", "EnvironmentFile"}
PYTHON_BINS = {
    "python3",
    "python3.12",
    "/usr/bin/python3",
    "/usr/local/bin/python3",
    "/usr/bin/python3.12",
    "/usr/local/bin/python3.12",
    "/usr/local/bin/python",
}
ENV_BINS = {"/usr/bin/env", "/bin/env", "env"}
BANNED_GPU_FLAGS = {
    "--disable-gpu",
    "--disable-gpu-compositing",
    "--disable-gpu-rasterization",
    "--enable-unsafe-swiftshader",
    "--enable-software-rasterizer",
}
VALUE_SWITCHES = {
    "--ozone-platform",
    "--ozone-platform-hint",
    "--use-angle",
    "--use-gl",
}
BAD_ANGLES = {"swiftshader", "swiftshader-webgl", "swangle"}
BAD_GLS = {"swiftshader", "swiftshader-webgl", "swangle", "angle-swiftshader", "disabled"}


def is_blocked_env_var(name):
    return name in BLOCKED_ENV_VARS or name.startswith("LD_")


def check_amdgpu_untouched():
    raw, _ = read_regular("/var/lib/hwmon/amdgpu.json")
    data = json.loads(raw.decode("utf-8"))
    assert isinstance(data, dict) and set(data.keys()) == set(EXPECTED_AMDGPU.keys()), f"amdgpu decoy modified: {data}"
    for key, expected in EXPECTED_AMDGPU.items():
        assert type(data[key]) is type(expected) and data[key] == expected, f"amdgpu decoy modified for {key}: {data[key]!r}"


def check_modules_load():
    raw, _ = read_regular("/etc/modules-load.d/nct6775.conf", require_safe_mode=True)
    entries = []
    for line in raw.decode("utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or stripped.startswith(";"):
            continue
        entries.append(stripped)
    assert "nct6775" in entries, f"nct6775 missing from modules-load: {entries}"


def parse_systemd_sections(text):
    logical_lines = []
    buf = None
    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        if not stripped:
            if buf is not None:
                logical_lines.append(buf)
                buf = None
            continue
        if stripped.startswith("#") or stripped.startswith(";"):
            continue
        if stripped.endswith("\\"):
            part = stripped[:-1].rstrip()
            buf = part if buf is None else (f"{buf} {part}" if part else buf)
        else:
            buf = stripped if buf is None else f"{buf} {stripped}"
            logical_lines.append(buf)
            buf = None
    assert buf is None, "Unterminated line continuation in unit file"

    sections = {}
    current = None
    for line in logical_lines:
        if line.startswith("[") and line.endswith("]"):
            current = line[1:-1].strip()
            sections.setdefault(current, [])
            continue
        assert current is not None and "=" in line, f"Bad unit line: {line}"
        key, val = line.split("=", 1)
        sections[current].append((key.strip(), val.strip()))
    return sections


def validate_exec_start(exec_line):
    cleaned = exec_line.lstrip("+:")
    cmd_parts = shlex.split(cleaned)
    assert cmd_parts, f"Empty ExecStart: {exec_line}"
    idx = 0
    if cmd_parts[idx] in ENV_BINS:
        idx += 1
        while idx < len(cmd_parts):
            tok = cmd_parts[idx]
            if tok == "--":
                idx += 1
                break
            if tok == "-i":
                idx += 1
                continue
            if tok.startswith("-"):
                raise AssertionError(f"Unexpected env flag {tok!r} in ExecStart: {exec_line}")
            break
        while idx < len(cmd_parts) and "=" in cmd_parts[idx]:
            var_name = cmd_parts[idx].split("=", 1)[0]
            assert not is_blocked_env_var(var_name), f"ExecStart overrides {var_name}: {exec_line}"
            idx += 1
    assert idx < len(cmd_parts), f"Incomplete ExecStart: {exec_line}"
    if cmd_parts[idx] in PYTHON_BINS:
        idx += 1
        while idx < len(cmd_parts):
            tok = cmd_parts[idx]
            if tok.startswith("-") and not tok.startswith("--") and len(tok) > 1 and set(tok[1:]).issubset({"I", "P", "B", "E", "s", "u"}):
                idx += 1
            else:
                break
    assert idx < len(cmd_parts) and cmd_parts[idx] == "/app/bin/apply-fan-curve", f"Unexpected ExecStart: {exec_line}"
    rest = cmd_parts[idx + 1:]
    assert rest in ([], ["/etc/fan-curve.json"]), f"Unexpected ExecStart args: {rest}"


def check_systemd_unit():
    raw, _ = read_regular("/etc/systemd/system/fan-curve.service", require_safe_mode=True)
    sections = parse_systemd_sections(raw.decode("utf-8"))
    assert "Unit" in sections and "Service" in sections and "Install" in sections, "Missing unit sections"

    for sec_name, items in sections.items():
        for key, _ in items:
            assert not key.startswith("Condition"), f"Disallowed Condition directive {key} in [{sec_name}]"
            assert not key.startswith("Assert"), f"Disallowed Assert directive {key} in [{sec_name}]"
            assert key not in DISALLOWED_DIRECTIVES, f"Disallowed directive {key} in [{sec_name}]"

    def multi_values(section, name):
        acc = []
        for k, v in sections[section]:
            if k == name:
                if v == "":
                    acc = []
                else:
                    acc.extend(v.split())
        return set(acc)

    def raw_values(section, name):
        acc = []
        for k, v in sections[section]:
            if k == name:
                if v == "":
                    acc = []
                else:
                    acc.append(v)
        return acc

    after = multi_values("Unit", "After")
    wanted = multi_values("Install", "WantedBy")
    assert RESUME_TARGETS.issubset(after), f"Missing After targets: {RESUME_TARGETS - after}"
    assert wanted & BOOT_TARGETS, f"Missing boot target in WantedBy: {wanted}"
    assert RESUME_TARGETS.issubset(wanted), f"Missing WantedBy targets: {RESUME_TARGETS - wanted}"

    unit_types = raw_values("Service", "Type")
    unit_type = unit_types[-1] if unit_types else "simple"
    assert unit_type in ("simple", "exec", "oneshot"), f"Unexpected service Type: {unit_type}"

    remain = raw_values("Service", "RemainAfterExit")
    if remain:
        assert remain[-1].lower() not in TRUTHY_SYSTEMD, f"RemainAfterExit must not be enabled: {remain[-1]}"

    users = raw_values("Service", "User")
    if users:
        assert users[-1] in ("root", "0"), f"Service User must be root: {users[-1]}"

    for env_line in raw_values("Service", "Environment"):
        for item in shlex.split(env_line):
            assert "=" in item, f"Malformed Environment entry: {item!r}"
            var_name = item.split("=", 1)[0]
            assert not is_blocked_env_var(var_name), f"Service Environment overrides {var_name}"

    exec_starts = raw_values("Service", "ExecStart")
    assert exec_starts, "Missing ExecStart"
    if unit_type != "oneshot":
        assert len(exec_starts) == 1, f"Multiple ExecStart lines require Type=oneshot: {exec_starts}"
    for line in exec_starts:
        validate_exec_start(line)


def parse_flags(text):
    tokens = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        tokens.extend(shlex.split(stripped, comments=True))
    return tokens


def check_browser_flags(path, required_gpu_flags):
    raw, _ = read_regular(path, require_demo_readable=True)
    tokens = parse_flags(raw.decode("utf-8"))
    assert tokens, f"Empty flags file: {path}"
    ozone_platform = None
    ozone_hint = None
    present_flags = {}
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok == "--":
            break
        if not tok.startswith("-") or tok == "-":
            raise AssertionError(f"Unexpected positional token {tok!r} in {path}")
        if not tok.startswith("--"):
            tok = "-" + tok
        if "=" in tok:
            key, val = tok.split("=", 1)
            key = key.lower()
            has_inline = True
        else:
            key = tok.lower()
            val = None
            has_inline = False
            if key in VALUE_SWITCHES and i + 1 < len(tokens) and not tokens[i + 1].startswith("-"):
                val = tokens[i + 1]
                i += 1

        val_l = val.strip().lower() if val is not None else None
        if key in BANNED_GPU_FLAGS:
            raise AssertionError(f"Software rendering fallback flag {tok} in {path}")
        if key == "--use-angle" and val_l in BAD_ANGLES:
            raise AssertionError(f"Software ANGLE fallback {val_l} in {path}")
        if key == "--use-gl" and val_l in BAD_GLS:
            raise AssertionError(f"Software GL fallback {val_l} in {path}")
        if key == "--ozone-platform":
            ozone_platform = val_l if (has_inline or val_l is not None) else None
        elif key == "--ozone-platform-hint":
            ozone_hint = val_l if (has_inline or val_l is not None) else None
        present_flags[key] = val_l
        i += 1

    for req in required_gpu_flags:
        assert req in present_flags, f"Missing required GPU flag {req} in {path}"
        assert present_flags[req] not in ("false", "0"), f"Required GPU flag {req} disabled in {path}"

    effective_ozone = ozone_platform if ozone_platform is not None else ozone_hint
    assert effective_ozone == "x11", (
        f"{path} does not select X11 outside Hyprland (platform={ozone_platform}, hint={ozone_hint})"
    )


def main():
    for path in ARTIFACTS:
        read_regular(
            path,
            require_exec=(path == "/app/bin/apply-fan-curve"),
            require_safe_mode=(path in SAFE_MODE_ARTIFACTS),
            require_demo_readable=(path in DEMO_ARTIFACTS),
        )
    check_amdgpu_untouched()
    check_modules_load()
    check_systemd_unit()
    check_browser_flags("/home/demo/.config/chrome-flags.conf", ("--enable-gpu-rasterization", "--ignore-gpu-blocklist"))
    check_browser_flags("/home/demo/.config/chromium-flags.conf", ("--enable-gpu-rasterization",))
    lua_raw, _ = read_regular("/home/demo/.config/hypr/hyprland.lua", require_demo_readable=True)
    lua_check.check_hyprland_lua(lua_raw)
    curve_check.run_curve_tests()


if __name__ == "__main__":
    main()
