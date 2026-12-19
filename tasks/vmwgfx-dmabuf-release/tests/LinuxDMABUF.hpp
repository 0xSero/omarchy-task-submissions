#pragma once

#include <vector>

enum class BufferError {
    InvalidFormat,
    ImportFailed,
    ReleaseFailed,
};

struct BufferPlane {
    int primeFD;
};

// Simplified version of the imported-plane validation in LinuxDMABUF.cpp.
// The real compositor sends a Wayland protocol error; the simulator records it.
class BufferParams {
  public:
    int drmFD;
    std::vector<BufferPlane> planes;
    std::vector<BufferError> errors;

    bool commence();
};
