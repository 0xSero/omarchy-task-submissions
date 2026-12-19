# Accelerated clients fail inside the Omarchy ARM VM

Hyprland 0.56.2 starts normally on my ARM64 VMware guest. The desktop uses SVGA3D, but Quickshell dies attaching its first accelerated Wayland buffer and Chromium fails GPU compositing. Both work if I force software rendering. I want to retain GPU acceleration for the desktop and both clients.

The reduced compositor code in `/app/src/LinuxDMABUF.cpp` reproduces the failing path. Run `bash /app/reproduce.sh` to build the simulator and see the failure. A separate diagnostic collected before reducing the case showed:

```
driver: vmwgfx
PRIME import: success, handle=42
GEM_CLOSE: ret=-1 errno=22 (Invalid argument)
VMW_UNREF_SURFACE: ret=0 errno=0 (Success)
```

A second GPU with a conventional GEM driver successfully released its imported handle normally. The simulation uses the relevant libdrm declarations in `/app/src/drm.hpp` and a small Wayland buffer request class. The vendor request is documented in that header. Device metadata can be absent and each import owns a handle on the compositor's actual DRM file descriptor.

Repair `/app/src/LinuxDMABUF.cpp` so valid accelerated imports succeed on the affected VMware device without breaking normal drivers or silently accepting failed buffer imports or failed cleanup. Retain the existing protocol-error behavior for genuine failures. The successful GEM close path must stay as cheap as before, without querying device metadata or attempting another release. Every acquired metadata reference must be released, and the correct device and imported handle must be used even when a request has multiple planes or the compositor handles multiple devices.

Keep changes within that file. The verifier links your code against an independent simulated libdrm implementation. No real GPU, kernel changes, display server or networking is needed.
