# 构建：docker buildx build --platform linux/arm64 -t jobpulse-nextjs services/nextjs
# 镜像源可换：docker.io 不通时用 --build-arg REGISTRY=mirror.gcr.io
ARG REGISTRY=docker.io
FROM ${REGISTRY}/oven/bun:1.4.5 AS build
WORKDIR /app
COPY package.json bun.lock ./
RUN bun install --frozen-lockfile
COPY . .
# 构建期用桩上游预渲染 `/`；NEXT_OUTPUT=standalone 只在镜像构建时开启
ENV NEXT_OUTPUT=standalone UPSTREAM_URL=http://127.0.0.1:3512
RUN bun docker/build-stub.ts & sleep 1 && bunx next build; code=$?; kill %1; exit $code

ARG REGISTRY
FROM ${REGISTRY}/oven/bun:1.4.5-slim AS run
WORKDIR /app
ENV NODE_ENV=production PORT=3511 HOSTNAME=0.0.0.0
COPY --from=build /app/dist/standalone ./
COPY --from=build /app/dist/static ./dist/static
USER bun
EXPOSE 3511
# 运行时必须提供 UPSTREAM_URL、SESSION_SECRET、APP_USER、APP_PASSWORD、REVALIDATE_TOKEN
CMD ["bun", "server.js"]
