# 构建上下文 = services/gateway-go。多架构：golang 与 distroless 基础镜像都有 linux/arm64。
FROM golang:1.27 AS build
WORKDIR /src
COPY go.mod go.sum ./
RUN go mod download
COPY . .
RUN CGO_ENABLED=0 go build -trimpath -o /out/gateway ./cmd/gateway
FROM gcr.io/distroless/static-debian12:nonroot
COPY --from=build /out/gateway /gateway
ENV ADDR=0.0.0.0:8080
EXPOSE 8080
ENTRYPOINT ["/gateway"]
