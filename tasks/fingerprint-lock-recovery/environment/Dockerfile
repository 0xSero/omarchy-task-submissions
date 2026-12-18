FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
# bin/omarchy-apply-lock, bin/omarchy-setup-security-fingerprint, and
# bin/omarchy-remove-security-fingerprint are the stock scripts from
# omacom/omarchy at 6520ac7d2527795b71781dc2659a42fa4ed859a3 (base of PR #7158).
WORKDIR /app
COPY bin/ /app/omarchy/bin/
COPY default/ /app/omarchy/default/
COPY stub-bin/fprintd-list /usr/bin/fprintd-list
COPY stub-bin/systemctl stub-bin/sudo stub-bin/omarchy-shell stub-bin/omarchy-hw-fingerprint \
     stub-bin/omarchy-pkg-missing stub-bin/omarchy-pkg-drop stub-bin/fprintd-enroll \
     stub-bin/fprintd-verify /usr/local/bin/
RUN useradd -m -s /bin/bash demo && \
    chmod 0755 /app/omarchy/bin/* /app/omarchy/default/systemd/system-sleep/fprintd-resume \
      /usr/bin/fprintd-list /usr/local/bin/* && \
    mkdir -p /etc/pam.d /usr/lib/systemd/system-sleep /etc/systemd/system \
      /var/lib/fprint /var/lib/omarchy-fp-test && \
    printf 'empty\n' >/var/lib/omarchy-fp-test/mode && \
    printf '#%%PAM-1.0\nauth include system-auth\n' >/etc/pam.d/sudo
ENV HOME=/home/demo USER=demo OMARCHY_PATH=/app/omarchy PATH=/app/omarchy/bin:/usr/local/bin:/usr/local/sbin:/usr/bin:/bin
