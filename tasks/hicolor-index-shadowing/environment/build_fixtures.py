"""Build-time only: lay out the synthetic icon files and the Telegram links."""

import os
import struct
import zlib

HOME = "/home/demo"
SYS = "/usr/share/icons/hicolor"
PINTA = "/usr/share/pinta/icons/hicolor"
FLATPAK = f"{HOME}/.local/share/flatpak/exports/share/icons/hicolor"
USER = f"{HOME}/.local/share/icons/hicolor"


def png(size):
    def chunk(kind, data):
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))
    raw = b"".join(b"\x00" + b"\x80\x80\x80\xff" * size for _ in range(size))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def svg(name):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 16 16">'
            f'<title>{name}</title><path d="M2 2h12v12H2z" fill="#2e3436"/></svg>\n').encode()


def put(directory, name):
    os.makedirs(directory, exist_ok=True)
    stem, ext = os.path.splitext(name)
    if ext == ".png":
        size = os.path.basename(os.path.dirname(directory)).split("x")[0]
        data = png(int(size) if size.isdigit() else 16)
    else:
        data = svg(stem)
    with open(os.path.join(directory, name), "wb") as fh:
        fh.write(data)


# Telegram Flatpak exports (symbolic tray icons + colour app icon)
for state in ("", "-attention", "-mute"):
    put(f"{FLATPAK}/symbolic/apps", f"org.telegram.desktop{state}-symbolic.svg")
for size in (16, 32, 48, 64, 128, 256, 512):
    put(f"{FLATPAK}/{size}x{size}/apps", "org.telegram.desktop.png")
put(f"{FLATPAK}/scalable/apps", "org.telegram.desktop.svg")

# The links made when Telegram's tray icon was fixed
os.makedirs(f"{USER}/symbolic/apps", exist_ok=True)
for state in ("", "-attention", "-mute"):
    name = f"org.telegram.desktop{state}-symbolic.svg"
    os.symlink(f"{FLATPAK}/symbolic/apps/{name}", f"{USER}/symbolic/apps/{name}")

# Pinta's private icon directory (added with gtk_icon_theme_add_search_path)
pinta_symbolic = """adjustments-brightnesscontrast edit-swap-vert effects-default help-website
image-flip-horizontal image-flip-vertical image-resize-canvas-base image-rotate-180
image-rotate-90ccw image-rotate-90cw layers-add-layer layers-duplicate-layer layers-merge-down
layers-move-layer-down layers-move-layer-up layers-remove-layer layers-rotate-zoom
tool-antialiasing-disabled tool-antialiasing-enabled tool-clonestamp tool-colorpicker
tool-ellipse tool-eraser tool-freeformshape tool-gradient tool-lasso tool-line tool-magicwand
tool-move-selection tool-paintbrush tool-paintbucket tool-pan tool-pencil tool-rectangle
tool-recolor tool-roundedrectangle tool-select-ellipse tool-select-rectangle tool-text
tool-zoom""".split()
for name in pinta_symbolic:
    put(f"{PINTA}/scalable/actions", f"{name}-symbolic.svg")
for name in """addins-manage adjustments-autolevel adjustments-blackandwhite adjustments-curves
adjustments-huesaturation adjustments-invertcolors adjustments-levels adjustments-posterize
adjustments-sepia edit-selection-erase edit-selection-fill edit-selection-invert
effects-artistic-inksketch effects-artistic-oilpainting effects-artistic-pencilsketch
effects-blurs-gaussianblur effects-distort-twist""".split():
    put(f"{PINTA}/16x16/actions", f"{name}.png")
for size in (16, 24, 32, 48, 96, 256):
    put(f"{SYS}/{size}x{size}/apps", "pinta.png")
put(f"{SYS}/scalable/apps", "pinta.svg")

# Blueman applet
for name in ("blueman-tray", "blueman-disabled", "blueman-active", "blueman-device"):
    put(f"{SYS}/scalable/status", f"{name}.svg")
for size in (16, 22, 24, 32, 48):
    put(f"{SYS}/{size}x{size}/apps", "blueman.png")
put(f"{SYS}/scalable/apps", "blueman.svg")

# A few other system icons that were always there
put(f"{SYS}/scalable/mimetypes", "image-openraster.svg")
put(f"{SYS}/48x48/mimetypes", "image-openraster.png")
put(f"{SYS}/24x24/apps", "org.gnome.Calculator.png")
put(f"{SYS}/scalable/apps", "org.gnome.Calculator.svg")
