from policy import available


def prepare(host, mode):
    if mode != "hibernate":
        return True
    if not available(host):
        return False
    try:
        if host.activation(host.target) is None:
            host.swapon(host.target)
    except OSError:
        return False
    return True


def finish(host, mode):
    if mode != "hibernate":
        return True
    try:
        if host.activation(host.target) is not None:
            host.swapoff(host.target)
    except OSError:
        return False
    return True
