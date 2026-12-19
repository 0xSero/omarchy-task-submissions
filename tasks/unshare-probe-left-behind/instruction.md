I run Omarchy's shell tests as a regular user inside a container, and one of them hangs the run. As `tester` (uid 1000, with subordinate ids in `/etc/subuid`), `bash /app/test/shell.d/windows-vm-mount-boundary-test.sh | cat` prints the test's skip line and then never returns. With its output going to a file it does return, but every run leaves a process behind.

Fix it in `/app/test/shell.d`. Where user namespaces are refused, the test must skip with exit 0, let whatever reads its output reach the end, and leave no process of its own behind.

Everything else must keep working:

- Where user namespaces work and your subordinate ids can be mapped, the test still re-runs itself as root in a new user and mount namespace with those ids mapped (`--map-auto` and `--map-root-user`) and private mount propagation, as it does today.
- Where user namespaces work but you have no subordinate ids, it skips with exit 0.
- Tests run in parallel, and other tests use `unshare` too: never stop a process this test did not start.

This container cannot create user namespaces of its own, so `/usr/bin/unshare` is a stand-in for util-linux's that plays a machine where they are refused or where they work; like the real one, it reads subordinate ids from `/etc/subuid` and `/etc/subgid`. Its header explains how to choose, for example `USERNS=available bash /app/test/shell.d/windows-vm-mount-boundary-test.sh` (run it as `tester`, for example with `su tester -c '...'`). Only `/app/test/shell.d/windows-vm-mount-boundary-test.sh` and `/app/test/shell.d/base-test.sh` are graded.
