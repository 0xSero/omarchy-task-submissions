This reduction ships Omarchy's Bash bootstrap and fresh PAM configuration before
the fix. The upgrade entry point models the release without a migration for
existing PAM files. The installer and migration run with a writable configuration
root, supplied by OMARCHY_ETC_DIR. They do not use sudo in the container. Linux-PAM
expands the per-user values during a real session open in the verifier.
