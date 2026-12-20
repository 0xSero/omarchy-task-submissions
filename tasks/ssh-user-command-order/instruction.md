I installed a newer command in my home directory, but Omarchy still runs the old copy from the system. I see it in a desktop terminal and when I run a command over SSH without an interactive shell. A pinned mise version and an account dispatcher are supposed to keep their existing precedence.

Make a user install win over the machine copy in both entry points. In a shell, keep the dev checkout and intentionally inherited tool directories ahead of mise; keep account dispatchers first. Starting a nested shell from an older session should repair the inherited order without adding duplicates or an implicit current directory. Preserve unrelated path entries and any forwarded SSH agent.

Fresh installs and upgraded machines should agree. The upgrade may change the exact stock legacy PAM configuration. Preserve a custom PATH, other PAM settings, and the per-user expansion of home directories. Re-running install or upgrade should leave an already-correct configuration alone.
