FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
# bin/omarchy-security-secure-boot is the stock script from omacom/omarchy at
# 70a1063c4f0184e467b6dc121ae8bf58cebb4a40 (base of PR #21745).
RUN apt-get update && apt-get install -y --no-install-recommends jq && rm -rf /var/lib/apt/lists/* && \
    useradd -m -s /bin/bash demo
WORKDIR /app
COPY bin/ /app/omarchy/bin/
COPY stub-bin/ /usr/local/bin/
RUN chmod 0755 /app/omarchy/bin/* /usr/local/bin/* && \
    mkdir -p /home/demo/test-root/sys/firmware/efi/efivars /home/demo/test-root/var/lib/omarchy/boot && \
    printf '\x06\x00\x00\x00\x00' >/home/demo/test-root/sys/firmware/efi/efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c && \
    chown -R demo:demo /home/demo
ENV HOME=/home/demo OMARCHY_PATH=/app/omarchy PATH=/app/omarchy/bin:/usr/local/bin:/usr/local/sbin:/usr/bin:/bin
