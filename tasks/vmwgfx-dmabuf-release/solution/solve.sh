#!/bin/bash
set -eu
cat > "${1:-/app}/src/LinuxDMABUF.cpp" <<'CPP'
#include "LinuxDMABUF.hpp"
#include "drm.hpp"

#include <cstring>

static int releaseVmwareSurface(int fd, uint32_t handle) {
    drmVersionPtr version = drmGetVersion(fd);
    const bool vmware = version && version->name &&
                        std::strcmp(version->name, "vmwgfx") == 0;
    if (version)
        drmFreeVersion(version);
    if (!vmware)
        return -1;

    drm_vmw_surface_arg arg{};
    arg.sid = static_cast<int32_t>(handle);
    arg.handle_type = DRM_VMW_HANDLE_LEGACY;
    return drmCommandWrite(fd, DRM_VMW_UNREF_SURFACE, &arg, sizeof(arg));
}

bool BufferParams::commence() {
    if (planes.empty()) {
        errors.push_back(BufferError::InvalidFormat);
        return false;
    }

    for (const auto& plane : planes) {
        uint32_t handle = 0;
        if (drmPrimeFDToHandle(drmFD, plane.primeFD, &handle)) {
            errors.push_back(BufferError::ImportFailed);
            return false;
        }

        if (drmCloseBufferHandle(drmFD, handle) && releaseVmwareSurface(drmFD, handle)) {
            errors.push_back(BufferError::ReleaseFailed);
            return false;
        }
    }
    return true;
}
CPP
