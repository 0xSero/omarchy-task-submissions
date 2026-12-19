#include "LinuxDMABUF.hpp"
#include "drm.hpp"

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

        if (drmCloseBufferHandle(drmFD, handle)) {
            errors.push_back(BufferError::ReleaseFailed);
            return false;
        }
    }
    return true;
}
