The Omarchy power panel says my last overnight suspend barely entered deep idle, even though the battery barely dropped. One recorded suspend lasted 8h 12m and showed 13% hardware sleep. The cumulative LPI reading increased by almost the entire elapsed time. Short sleeps look fine, and a different machine really did spend a long suspend at 0%.

Repair the sleep telemetry hook under `/app/bin`. Keep the power panel and its short-sleep, non-s2idle, and battery history behavior. The bundled demo replays two records without suspending the computer.

For long s2idle sleeps, use the trustworthy duration when the kernel readings corroborate a wrapped nonzero reading. Retain a genuine zero or plausible short reading when a wrap is ambiguous. Missing, reset, or implausible counters should not invent a residency value, and a usable fallback should still work. Preserve the battery drain fields and the result shown after reboot from persistent history.
