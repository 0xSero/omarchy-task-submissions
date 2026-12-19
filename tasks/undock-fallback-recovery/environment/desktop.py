from recover import Recovery


class Desktop:
    disabled = True  # persisted internal-monitor-disable toggle
    lid_open = True  # True, False, or None when unknown

    def monitors(self):
        # hyprctl monitors all -j, decoded
        return [
            dict(name="eDP-1", disabled=True, width=0, height=0),
            dict(name="FALLBACK", disabled=False, width=1920, height=1080),
        ]

    def external_connected(self):
        # Physical DRM connector status, True / False / None
        return False

    def enable(self, name):
        print("Enable", name)
        return True

    def clear(self):
        print("Cleared disable toggle")
        self.disabled = False


if __name__ == "__main__":
    desktop = Desktop()
    watcher = Recovery(desktop)
    for _ in range(3):
        print("Recovered", watcher.tick(), "toggle", desktop.disabled)
