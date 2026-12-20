def available(host):
    return host.image_present and host.activation(host.target) is not None


def setup(host):
    if not available(host):
        return False
    rows = host.fstab.splitlines()
    try:
        for i, row in enumerate(rows):
            fields = row.split()
            if fields[:1] == [host.target] and fields[2] == "swap":
                fields[3] += ",noauto"
                rows[i] = " ".join(fields)
                host.write_fstab("\n".join(rows) + "\n")
                break
        host.install("hook")
        host.install("bypass")
    except OSError:
        return False
    return True
