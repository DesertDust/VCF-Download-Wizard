# VCF Download Wizzard - (c) ICTBIT. Proprietary.
FROM python:3.12-slim AS build
WORKDIR /build
COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

FROM python:3.12-slim
LABEL org.opencontainers.image.title="VCF Download Wizzard" \
      org.opencontainers.image.vendor="ICTBIT" \
      org.opencontainers.image.url="https://www.ictbit.com" \
      org.opencontainers.image.licenses="LicenseRef-ICTBIT-Proprietary" \
      org.opencontainers.image.description="Web GUI for the Broadcom VCF Download Tool"
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8080
COPY --from=build /install /usr/local
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin vcfw
WORKDIR /app
COPY LICENSE ./LICENSE
COPY app ./app
USER 10001
EXPOSE 8080
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080", "--proxy-headers", "--forwarded-allow-ips", "*", "--no-server-header", "--timeout-keep-alive", "75"]
