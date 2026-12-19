#pragma once

#include <cstddef>
#include <cstdint>

// Small ABI-compatible-in-spirit declarations for the relevant libdrm calls.
// They deliberately omit the unrelated fields from the real libdrm API.
struct drmVersion {
    char* name;
};
using drmVersionPtr = drmVersion*;

int drmPrimeFDToHandle(int drmFD, int primeFD, uint32_t* handle);
int drmCloseBufferHandle(int drmFD, uint32_t handle);
drmVersionPtr drmGetVersion(int drmFD);
void drmFreeVersion(drmVersionPtr version);

// vmwgfx's surface reference API. A legacy surface handle can be released
// with DRM_VMW_UNREF_SURFACE and a drm_vmw_surface_arg. The handle_type field
// distinguishes legacy surface handles from PRIME handles.
enum drm_vmw_handle_type {
    DRM_VMW_HANDLE_LEGACY = 0,
    DRM_VMW_HANDLE_PRIME = 1,
};
struct drm_vmw_surface_arg {
    int32_t sid;
    drm_vmw_handle_type handle_type;
};
constexpr unsigned long DRM_VMW_UNREF_SURFACE = 10;
int drmCommandWrite(int drmFD, unsigned long request, void* data, std::size_t size);
