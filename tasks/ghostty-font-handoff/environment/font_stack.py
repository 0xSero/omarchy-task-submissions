"""Read the regular terminal fonts shown in the picker."""


def families(config):
    stack = []
    for line in config.read_text(encoding="utf-8").splitlines():
        key, sep, value = line.partition("=")
        if sep and key.strip() == "font-family":
            family = value.strip().strip('"')
            if family:
                stack.append(family)
            else:
                stack.clear()
    return stack
