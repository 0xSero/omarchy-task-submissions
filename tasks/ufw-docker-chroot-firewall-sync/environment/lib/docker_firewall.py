"""Install the Docker forwarding table."""
import os
from pathlib import Path

BEGIN = "# BEGIN UFW AND DOCKER"
END = "# END UFW AND DOCKER"


def services():
    for item in os.environ.get("OMARCHY_DOCKER_ALLOWLIST", "").split():
        address, service = item.split(":")
        port, proto = service.split("/")
        yield address, int(port), proto


def docker_block():
    rules = [BEGIN, "*filter", ":DOCKER-USER - [0:0]"]
    for address, port, proto in services():
        rules.append(f"-A DOCKER-USER -d {address} -p {proto} --dport {port} -j ACCEPT")
    rules += ["-A DOCKER-USER -j RETURN", "COMMIT", END]
    return "\n".join(rules) + "\n"


def install(path):
    with path.open("a") as stream:
        stream.write(docker_block())


if __name__ == "__main__":
    install(Path(os.environ["ETC_UFW"]) / "after.rules")
