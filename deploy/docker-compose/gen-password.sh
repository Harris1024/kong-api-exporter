#!/bin/bash
# 使用 Docker 生成 .htpasswd 文件

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
NGINX_DIR="$SCRIPT_DIR/nginx"

USER=${1:-admin}
PASS=${2:-admin123}

echo "Generating .htpasswd for user: $USER"

# 使用 httpd 镜像生成密码
docker run --rm -i httpd:alpine htpasswd -nb "$USER" "$PASS" > "$NGINX_DIR/.htpasswd"

echo "Generated $NGINX_DIR/.htpasswd"
echo "Username: $USER"
echo "Password: $PASS"

# 生成 Basic Auth token
TOKEN=$(echo -n "$USER:$PASS" | base64)
echo "Basic Auth token: $TOKEN"
echo
echo "Please update docker-compose.yml with this token for kong-api-exporter!"

# 显示当前配置
echo
echo "Current .htpasswd content:"
cat "$NGINX_DIR/.htpasswd"
