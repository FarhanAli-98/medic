FROM node:24-slim

ENV NODE_ENV=production \
    APP_ENV=production GIVING_HOST=0.0.0.0 GIVING_PORT=4317 GIVING_DB=/data/giving.sqlite
WORKDIR /app

# The runtime has no npm dependencies. TypeScript and @types/node are only used by npm run check.
COPY package.json giving.ts server.ts ./
COPY public ./public

# Run as the image's unprivileged node user. /data holds the SQLite database and is the only path the app writes to.
RUN mkdir /data && chown node:node /data
USER node
VOLUME /data

EXPOSE 4317
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
  CMD ["node", "-e", "fetch('http://127.0.0.1:' + process.env.GIVING_PORT + '/healthz', { signal: AbortSignal.timeout(2000) }).then(r => process.exit(r.ok ? 0 : 1), () => process.exit(1))"]
CMD ["node", "--disable-warning=ExperimentalWarning", "server.ts"]
