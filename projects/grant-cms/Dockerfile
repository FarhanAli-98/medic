FROM node:24-slim

ENV NODE_ENV=production \
    APP_ENV=production APP_HOST=0.0.0.0 PORT=3030 CONTENT_FILE=/data/content.json
WORKDIR /app

# The app has no npm dependencies.
COPY package.json data.mjs server.mjs views.mjs ./
COPY public ./public

# Run as the image's unprivileged node user. /data holds the content file and is the only path the app writes to.
RUN mkdir /data && chown node:node /data
USER node
VOLUME /data

EXPOSE 3030
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
  CMD ["node", "-e", "fetch('http://127.0.0.1:' + process.env.PORT + '/healthz', { signal: AbortSignal.timeout(2000) }).then(r => process.exit(r.ok ? 0 : 1), () => process.exit(1))"]
CMD ["node", "server.mjs"]
