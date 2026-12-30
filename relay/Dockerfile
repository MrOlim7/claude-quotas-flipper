FROM node:22-slim AS claude
ARG CLAUDE_CODE_VERSION=latest
RUN npm install -g "@anthropic-ai/claude-code@${CLAUDE_CODE_VERSION}" \
    && cp -L "$(command -v claude)" /claude

FROM python:3.13-slim
RUN openssl version \
    && useradd --uid 10001 --home-dir /data --create-home relay \
    && chmod 700 /data
COPY --from=claude /claude /usr/local/bin/claude
COPY relay.py /app/
COPY quotas /app/quotas

# The volume holds the Claude Code sign-in, the relay key and the relay token.
ENV HOME=/data PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /data
VOLUME /data
USER relay
EXPOSE 8766
HEALTHCHECK --interval=60s --timeout=5s --start-period=10s CMD ["python3", "-c", "\
import ssl, urllib.request; \
urllib.request.urlopen('https://127.0.0.1:8766/healthz', timeout=4, context=ssl._create_unverified_context())"]
ENTRYPOINT ["python3", "/app/relay.py"]
CMD ["serve", "--bind", "0.0.0.0"]
