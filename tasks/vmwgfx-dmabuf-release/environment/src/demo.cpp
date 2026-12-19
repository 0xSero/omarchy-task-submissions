#include "LinuxDMABUF.hpp"
#include "drm.hpp"

#include <cerrno>
#include <iostream>

int drmPrimeFDToHandle(int, int primeFD, uint32_t* handle) {
    *handle = static_cast<uint32_t>(primeFD + 35);
    std::cout << "PRIME import: success, handle=" << *handle << '\n';
    return 0;
}

int drmCloseBufferHandle(int drmFD, uint32_t handle) {
    if (drmFD != 18) {
        std::cout << "GEM_CLOSE: success, handle=" << handle << '\n';
        return 0;
    }
    errno = EINVAL;
    std::cout << "GEM_CLOSE: ret=-1 errno=22 (Invalid argument)\n";
    return -1;
}

drmVersionPtr drmGetVersion(int drmFD) {
    static char vmware[] = "vmwgfx";
    static char native[] = "amdgpu";
    return new drmVersion{drmFD == 18 ? vmware : native};
}

void drmFreeVersion(drmVersionPtr version) {
    delete version;
}

int drmCommandWrite(int drmFD, unsigned long request, void* data, std::size_t size) {
    if (drmFD != 18 || request != DRM_VMW_UNREF_SURFACE ||
        size != sizeof(drm_vmw_surface_arg) || !data)
        return -1;
    auto* arg = static_cast<drm_vmw_surface_arg*>(data);
    if (arg->sid != 42 || arg->handle_type != DRM_VMW_HANDLE_LEGACY)
        return -1;
    std::cout << "VMW_UNREF_SURFACE: ret=0 errno=0 (Success)\n";
    return 0;
}

int main() {
    BufferParams native{17, {{7}}, {}};
    BufferParams vmware{18, {{7}}, {}};
    const bool normal = native.commence();
    const bool affected = vmware.commence();
    std::cout << "Native GPU: " << (normal ? "accepted" : "rejected") << '\n';
    std::cout << "VMware GPU: " << (affected ? "accepted" : "rejected") << '\n';
    return normal && affected ? 0 : 1;
}
