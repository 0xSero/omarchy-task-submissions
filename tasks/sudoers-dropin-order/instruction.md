On systems that ship a letter-prefixed `/etc/sudoers.d` drop-in such as
`allow-users-in-wheel`, `omarchy-sudo-passwordless` reports that passwordless
sudo is enabled, yet sudo still asks for a password. The generated drop-in is
evaluated before the letter-prefixed policy, so the later rule overrides it.

Inspect and repair the passwordless-sudo helper and its boot cleanup config in
`/app`:

- `/app/bin/omarchy-sudo-passwordless` (helper library `/app/bin/omarchy-security-functions` is available alongside it)
- `/app/etc/tmpfiles.d/omarchy-nopasswd-sudo.conf`

What must work:

- Newly created temporary and permanent grants must use a filename under
  `/etc/sudoers.d` that sorts **after** common letter-prefixed drop-ins such as
  `allow-users-in-wheel` under `LC_ALL=C` (for example a
  `zz-omarchy-nopasswd-<uid>` prefix; the verifier checks this concrete
  ordering), so their `NOPASSWD: ALL` rule is effective. Keep the root-owned
  `0440` rule format, deadlines, timer behavior, and permanent-grant semantics.
- Existing installations may already have legacy `99-omarchy-*` grants. Status
  and reading must still recognize those legacy temporary and permanent rules;
  enabling, disabling, expiry cleanup, package-removal cleanup, and boot
  cleanup must remove the legacy namespace as well as the new one, without
  removing unrelated administrator policies.
- The boot cleanup config must cover the transient grant namespaces (active
  `r!` lines for the new prefix and the legacy `99-` namespace), while routine
  (non-boot) tmpfiles runs leave live grants intact. Permanent grants are
  handled by enable/disable/package-removal cleanup rather than boot tmpfiles.
- Preserve existing safety behavior: reject invalid durations/accounts and
  symlinks, quarantine unrecognized files in the owned namespace instead of
  deleting administrator policy, keep lock/package-removal blocker behavior,
  and keep the helper's package hook contract working. Preserve the existing
  helper function names/dispatch structure (`rule_file`, `read_grant`,
  `enable_locked`, `cleanup_uid_locked`, `package_removing_locked`,
  `cleanup_all_locked`, `verify_boot_cleanup`; `read_grant` returns 2 for
  unsafe/unreadable grants and 3 when absent).
