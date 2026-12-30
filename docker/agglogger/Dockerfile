# Build context: a checkout of 0xPolygon/jhilliard's agglogger/ folder at the pinned commit (see the
# Makefile's publish-agglogger target). The source is internal, so this image is built by hand.
FROM --platform=$BUILDPLATFORM golang:1.27.5-alpine AS build
ARG TARGETOS
ARG TARGETARCH
WORKDIR /app
COPY go.mod go.sum ./
RUN go mod download
COPY . .
RUN CGO_ENABLED=0 GOOS=${TARGETOS} GOARCH=${TARGETARCH} go build -trimpath -o /app/agglogger .

FROM alpine:3.22
LABEL author="devtools@polygon.technology"
LABEL description="Agglayer logger"
RUN apk --no-cache add ca-certificates
WORKDIR /
COPY --from=build /app/agglogger .
ENTRYPOINT ["./agglogger", "run", "--config", "config.json"]
