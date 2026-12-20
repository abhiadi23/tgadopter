# Alpine (musl) so the fork's linux-x64 release binary runs as built.
FROM python:3.12-alpine3.22
RUN apk add --no-cache build-base rust cargo git libffi-dev openssl-dev \
    bash wget tar icu-libs libstdc++ zlib
# Render passes service env vars as build args; set FORK_URL in the dashboard.
ARG FORK_URL
RUN test -n "$FORK_URL" && wget -qO- "$FORK_URL" | tar -xz -C /usr/local/bin \
    && chmod +x /usr/local/bin/N_m3u8DL-RE && N_m3u8DL-RE --version || true
RUN pip install --no-cache-dir maturin git+https://github.com/abhiadi23/cbgram
WORKDIR /app
COPY . .
RUN pip install --no-cache-dir .
CMD ["python", "bot.py"]
