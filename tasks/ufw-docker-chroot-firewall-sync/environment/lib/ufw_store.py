"""Append input rules for the packaged UFW command."""


def add_input_rule(path, proto, port, src=None, dst=None):
    scope = f" -s {src} -d {dst}" if src else ""
    rule = f"-A ufw-user-input{scope} -p {proto} --dport {port} -j ACCEPT\n"
    with path.open("a") as stream:
        stream.write(rule)
