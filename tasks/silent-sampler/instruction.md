# Removing the thermals widget freezes the Omarchy bar

The NPU sampler can be completely silent or stop halfway through a line.
A buffered reader then holds the stream lock while the plugin tries to
close it. Sometimes the widget vanishes during helper startup instead.
Repair collect(spawn, stopped, emit) in /app/repair.py using the Python
standard library. We use real subprocess pipes and synthetic telemetry.

* stopped() is a cheap, sticky boolean probe. If already true return without
  spawning. Otherwise call spawn() once. It returns a fresh subprocess.Popen
  with binary stdout=PIPE, or raises OSError if unavailable (return quietly).
  Stop may arrive inside spawn. Recheck before reading or emitting.
* Deliver each complete valid reading in order via emit(percent), including
  duplicates. A record is exactly b"NPU " plus one to three ASCII decimal
  digits in 0..100 and a newline (LF or CRLF). Leading zeros are allowed.
  No other whitespace. Ignore noise, invalid bytes, oversized lines and a
  final unterminated line. Bound retained input independently of line length.
  Do not turn the suffix of an oversized line into a new reading.
* Check for stop at least every 100 ms while waiting, even mid-record.
  Stop immediately after a probe returns true or emit raises BrokenPipeError.
  Do not emit any further buffered samples. Other emit exceptions must
  propagate after cleanup. EOF ends sampling even if the child is still live.
* On all exits close our pipe, reap the child and leave no readers running.
  Give a live child SIGTERM first and allow at least 100 ms for a clean
  exit before escalating to SIGKILL if needed. Finish cleanup within one
  second of stop, EOF or observer failure on a normally scheduled system.
  Do not wait for EOF on cancellation. Signal only the returned child.
  Callbacks return promptly. There are no grandchildren.

The launcher owns the process options. Preserve the three-callback API.
