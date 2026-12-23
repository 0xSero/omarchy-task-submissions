FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
WORKDIR /app
COPY bin/ /app/bin/
COPY fixtures/ /app/fixtures/
RUN chmod +x /app/bin/omarchy-apply-gpu-memory /app/bin/omarchy-boot-cmdline /app/bin/omarchy-boot-backend && \
    mkdir -p /app/fixtures/hybrid-desktop/drivers/nvidia /app/fixtures/hybrid-desktop/drivers/amdgpu && \
    ln -s /app/fixtures/hybrid-desktop/drivers/nvidia /app/fixtures/hybrid-desktop/pci/0000:01:00.0/driver && \
    ln -s /app/fixtures/hybrid-desktop/drivers/amdgpu /app/fixtures/hybrid-desktop/pci/0000:79:00.0/driver
ENV PATH="/app/bin:${PATH}"
