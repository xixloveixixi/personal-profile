FROM golang:1.26-alpine AS builder
WORKDIR /app
# Go module proxy: default CN mirror (mainland build hosts); override with
# --build-arg GOPROXY=https://proxy.golang.org,direct elsewhere.
ARG GOPROXY=https://goproxy.cn,direct
ENV GOPROXY=$GOPROXY
COPY go.mod go.sum ./
RUN go mod download
COPY . .
RUN CGO_ENABLED=0 go build -o server ./cmd/server

FROM alpine:3.19
WORKDIR /app
RUN addgroup -S appgroup && adduser -S appuser -G appgroup
COPY --from=builder --chown=appuser:appgroup /app/server .
USER appuser
EXPOSE 8080
CMD ["./server"]
