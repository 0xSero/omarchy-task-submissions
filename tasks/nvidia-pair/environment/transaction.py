from preflight import MODULE, ready


def targets(rows, kernels, dkms=False):
    if not ready(rows, kernels, dkms):
        return None
    return [MODULE[k] for k in kernels]
