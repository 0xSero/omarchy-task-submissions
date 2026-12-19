FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
WORKDIR /app
ENV PATH="/app/bin:${PATH}" PYTHONDONTWRITEBYTECODE=1
COPY bin/ bin/
COPY lib/ lib/
COPY fixtures/ fixtures/
COPY reproduce.sh .
RUN chmod 755 bin/* reproduce.sh && cp bin/ufw /usr/local/bin/ufw && chmod 444 lib/packet_sim.py lib/ufw_store.py
