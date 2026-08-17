# echo "$GHCR_PAT" | docker login ghcr.io -u theunisjohn --password-stdin

docker buildx build --platform linux/amd64,linux/arm64 --push -t ghcr.io/theunisjohn/vantage:1.0 .
