# Ctrl+P printed the wrong picture

A WebP saved as `map.png` opened fine in Omaview. Ctrl+P queued garbage. Turning the image helped, but after I hit Print on two photos and switched tabs, one job lost its file. My phone pictures can also come out mirrored the wrong way.

Repair `/app/panel.py` and `/app/print_job.py`. This is an offline reduction. `/app/viewer.py` supplies the viewer and print interfaces. There is no desktop, printer or external converter to call. Keep the `print_current(view, station)` entry point.

## What a press means

- No picture means no work or notice. Each press on a picture schedules one worker through `station.defer`. Keep the UI responsive. Do no rendering, file I/O or printer work in the key handler.
- Print that press's full picture, using the original basename as the job title. Navigation, a change of rotation, or replacement or removal of the source file can happen before the worker runs. Jobs can run and finish in different orders.
- For a PNG, JPEG or TIFF with orientation 1 and no effective user turn, keep the exact encoded bytes, including any profiles. Use the format recorded by the decoder, regardless of the filename.
- Otherwise hand off **one PNG** of the displayed pixels at full resolution. Apply the EXIF orientation to the stored raster first, then the user's clockwise quarter turns. Preserve alpha. Use the provided PNG encoder or produce equivalent non-interlaced 8-bit RGBA PNG. The queue does not interpret orientation metadata.

## Handoff

Give `station.submit` a different regular file in `station.spool` for each live job. The spooler may open it **only when it finishes**. Report `station.notice(title, success)` exactly once for each job, using the result at completion. A worker that cannot prepare or submit its job must report failure without retrying. A callback may run before `submit` returns.

Release the job's temporary file at completion, including rejection and failed handoff. Leave source files, unrelated spool entries and other pending jobs alone. Do not fall back to raw bytes after a rendering failure.
