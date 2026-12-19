#include "LinuxDMABUF.hpp"
#include "drm.hpp"

#include <cstdint>
#include <cstdlib>
#include <iostream>
#include <map>
#include <set>
#include <stdexcept>
#include <string>
#include <tuple>
#include <utility>
#include <vector>

struct Device {
    std::string name;
    bool versionAvailable = true;
    bool nameAvailable = true;
};

struct Plane {
    uint32_t handle;
    int importResult;
    int gemResult;
    int vendorResult;
};

using Key = std::pair<int, int>;
using Handle = std::pair<int, uint32_t>;
using Event = std::tuple<char, int, uint32_t>;

static std::map<int, Device> devices;
static std::map<Key, Plane> imports;
static std::map<Handle, Plane> handles;
static std::set<drmVersionPtr> versions;
static std::vector<Event> events;
static std::vector<int> queries;
static std::set<Handle> released;

static void require(bool condition, const std::string& message) {
    if (!condition)
        throw std::runtime_error(message);
}

static void reset() {
    require(versions.empty(), "version metadata leaked");
    devices.clear();
    imports.clear();
    handles.clear();
    events.clear();
    queries.clear();
    released.clear();
}

static void add(int fd, int primeFD, uint32_t handle, int gemResult,
                int vendorResult, int importResult = 0) {
    imports.emplace(Key{fd, primeFD}, Plane{handle, importResult, gemResult, vendorResult});
}

int drmPrimeFDToHandle(int fd, int primeFD, uint32_t* handle) {
    events.emplace_back('I', fd, static_cast<uint32_t>(primeFD));
    require(imports.count({fd, primeFD}) == 1, "wrong fd or PRIME fd");
    require(handle != nullptr, "missing output handle");
    const Plane& plane = imports.at({fd, primeFD});
    if (!plane.importResult) {
        *handle = plane.handle;
        handles.emplace(Handle{fd, plane.handle}, plane);
    }
    return plane.importResult;
}

int drmCloseBufferHandle(int fd, uint32_t handle) {
    events.emplace_back('G', fd, handle);
    require(handles.count({fd, handle}) == 1, "GEM close on unimported handle");
    require(!released.count({fd, handle}), "double release");
    int result = handles.at({fd, handle}).gemResult;
    if (!result)
        released.emplace(fd, handle);
    return result;
}

drmVersionPtr drmGetVersion(int fd) {
    queries.push_back(fd);
    require(devices.count(fd) == 1, "metadata requested from wrong fd");
    auto& device = devices.at(fd);
    if (!device.versionAvailable)
        return nullptr;
    auto* version = new drmVersion{device.nameAvailable ? device.name.data() : nullptr};
    versions.insert(version);
    return version;
}

void drmFreeVersion(drmVersionPtr version) {
    require(versions.erase(version) == 1, "freed null, foreign or already released metadata");
    delete version;
}

int drmCommandWrite(int fd, unsigned long request, void* data, std::size_t size) {
    require(devices.count(fd) && devices.at(fd).name == "vmwgfx",
            "VMware ioctl on another driver");
    require(request == DRM_VMW_UNREF_SURFACE, "wrong vendor ioctl");
    require(data && size == sizeof(drm_vmw_surface_arg), "wrong vendor ioctl argument");
    auto* arg = static_cast<drm_vmw_surface_arg*>(data);
    require(arg->handle_type == DRM_VMW_HANDLE_LEGACY, "wrong handle type");
    uint32_t handle = static_cast<uint32_t>(arg->sid);
    events.emplace_back('V', fd, handle);
    require(handles.count({fd, handle}) == 1, "vendor release on wrong handle");
    require(!released.count({fd, handle}), "vendor release after successful GEM close");
    int result = handles.at({fd, handle}).vendorResult;
    if (!result)
        released.emplace(fd, handle);
    return result;
}

static void check(BufferParams& params, bool expected, std::vector<BufferError> errors,
                  std::vector<Event> expectedEvents, std::vector<int> expectedQueries,
                  std::set<Handle> expectedReleases) {
    require(params.commence() == expected, "unexpected buffer acceptance");
    require(params.errors == errors, "protocol errors changed");
    require(events == expectedEvents, "unexpected import/release call sequence");
    // A request may safely reuse a driver lookup for later planes on the same fd.
    // Independent requests must still identify their own device.
    bool requestScopedLookup = expectedQueries.size() > 1 &&
        std::set<int>(expectedQueries.begin(), expectedQueries.end()).size() == 1 &&
        queries == std::vector<int>{expectedQueries.front()};
    require(queries == expectedQueries || requestScopedLookup,
            "unexpected device metadata queries");
    require(released == expectedReleases, "release ownership mismatch");
    require(versions.empty(), "version metadata leaked");
}

int main() {
    try {
        // Successful standard GEM release: no vendor or metadata ioctl.
        for (const auto& driver : {"amdgpu", "vmwgfx", "i915"}) {
            reset();
            devices.emplace(19, Device{driver});
            add(19, 7, 321, 0, -1);
            BufferParams params{19, {{7}}, {}};
            check(params, true, {}, {{'I',19,7},{'G',19,321}}, {}, {{19,321}});
        }

        // Reproduce the failure on vmwgfx and vary handles and descriptors.
        for (const auto& [fd, prime, handle] :
             std::vector<std::tuple<int,int,uint32_t>>{{18,7,42},{73,4,923},{8,19,0xf0000004u}}) {
            reset();
            devices.emplace(fd, Device{"vmwgfx"});
            add(fd, prime, handle, -1, 0);
            BufferParams params{fd, {{prime}}, {}};
            check(params, true, {},
                  {{'I',fd,static_cast<uint32_t>(prime)},{'G',fd,handle},{'V',fd,handle}},
                  {fd}, {{fd,handle}});
        }

        // The vendor operation itself can fail; don't hide that protocol error.
        reset();
        devices.emplace(22, Device{"vmwgfx"});
        add(22, 7, 101, -1, -5);
        BufferParams failedVendor{22, {{7}}, {}};
        check(failedVendor, false, {BufferError::ReleaseFailed},
              {{'I',22,7},{'G',22,101},{'V',22,101}}, {22}, {});

        // Unknown/other device and null device metadata all retain GEM failure.
        for (const auto& device : std::vector<Device>{
                {"amdgpu"}, {"vmwgfx-extra"}, {"", true, false}, {"vmwgfx", false, true}}) {
            reset();
            devices.emplace(31, device);
            add(31, 2, 834, -1, 0);
            BufferParams params{31, {{2}}, {}};
            check(params, false, {BufferError::ReleaseFailed},
                  {{'I',31,2},{'G',31,834}}, {31}, {});
        }

        // Unrelated import validation and error paths should remain intact.
        reset();
        BufferParams empty{11, {}, {}};
        check(empty, false, {BufferError::InvalidFormat}, {}, {}, {});
        reset();
        devices.emplace(55, Device{"vmwgfx"});
        add(55, 5, 77, 0, 0, -22);
        BufferParams failedImport{55, {{5}}, {}};
        check(failedImport, false, {BufferError::ImportFailed}, {{'I',55,5}}, {}, {});

        // Multiple planes: each handle is released through its own result.
        reset();
        devices.emplace(14, Device{"vmwgfx"});
        add(14, 4, 324, -1, 0);
        add(14, 5, 987, 0, -1);
        add(14, 6, 999, -1, 0);
        BufferParams multi{14, {{4},{5},{6}}, {}};
        check(multi, true, {},
              {{'I',14,4},{'G',14,324},{'V',14,324},
               {'I',14,5},{'G',14,987},{'I',14,6},{'G',14,999},{'V',14,999}},
              {14,14}, {{14,324},{14,987},{14,999}});

        // Stop processing at first failure and preserve previously released handles.
        reset();
        devices.emplace(66, Device{"vmwgfx"});
        add(66, 4, 34, 0, 0);
        add(66, 5, 45, -1, -1);
        add(66, 6, 56, 0, 0);
        BufferParams brokenMulti{66, {{4},{5},{6}}, {}};
        check(brokenMulti, false, {BufferError::ReleaseFailed},
              {{'I',66,4},{'G',66,34},{'I',66,5},{'G',66,45},{'V',66,45}},
              {66}, {{66,34}});

        // Process different devices in one process to catch a cached global driver.
        reset();
        devices.emplace(12, Device{"vmwgfx"});
        devices.emplace(13, Device{"i915"});
        add(12, 8, 123, -1, 0);
        add(13, 8, 456, -1, 0);
        BufferParams vmware{12, {{8}}, {}};
        check(vmware, true, {}, {{'I',12,8},{'G',12,123},{'V',12,123}},
              {12}, {{12,123}});
        events.clear();
        queries.clear();
        BufferParams other{13, {{8}}, {}};
        check(other, false, {BufferError::ReleaseFailed}, {{'I',13,8},{'G',13,456}},
              {13}, {{12,123}});

        std::cout << "All buffer acceptance, release, and metadata cases passed.\n";
        return 0;
    } catch (const std::exception& e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
