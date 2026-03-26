#!/usr/bin/env python3
"""
设置脚本：生成 .htpasswd 和配置文件
"""

import subprocess
import sys
import os
import base64


def run_cmd(cmd, check=True):
    """运行命令并返回输出"""
    print(f"$ {cmd}")
    try:
        result = subprocess.run(
            cmd,
            shell=True,
            capture_output=True,
            text=True
        )
        if result.stdout:
            print(result.stdout)
        if result.stderr and result.returncode != 0:
            print(result.stderr, file=sys.stderr)
        if check:
            result.check_returncode()
        return result
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)


def generate_htpasswd(username, password):
    """使用 Docker httpd 镜像生成 htpasswd"""
    nginx_dir = os.path.join(os.path.dirname(__file__), "nginx")
    htpasswd_file = os.path.join(nginx_dir, ".htpasswd")

    print(f"Generating .htpasswd for user: {username}")

    # 使用 Docker httpd 镜像
    cmd = f'docker run --rm -i httpd:alpine htpasswd -nb {username} {password}'
    result = run_cmd(cmd, check=True)

    # 写入文件
    with open(htpasswd_file, 'w', encoding='utf-8') as f:
        f.write(result.stdout.strip() + '\n')

    print(f"Written to: {htpasswd_file}")

    # 生成 Basic Auth token
    token = base64.b64encode(f"{username}:{password}".encode('utf-8')).decode('ascii')
    print(f"\nUsername: {username}")
    print(f"Password: {password}")
    print(f"Basic Auth token: {token}")
    print(f"\nPlease ensure this token is set in docker-compose.yml for KONG_ADMIN_BASIC_AUTH")

    return token


def main():
    username = "admin"
    password = "admin123"

    if len(sys.argv) >= 2:
        username = sys.argv[1]
    if len(sys.argv) >= 3:
        password = sys.argv[2]

    print("=" * 60)
    print("Kong API Exporter - Docker Compose Setup")
    print("=" * 60)
    print()

    # 检查 Docker 是否可用
    try:
        run_cmd("docker --version", check=True)
    except SystemExit:
        print("\nDocker is required but not found. Please install Docker first.")
        sys.exit(1)

    print()
    token = generate_htpasswd(username, password)

    print()
    print("=" * 60)
    print("Next steps:")
    print("1. Review docker-compose.yml")
    print("2. Run: docker-compose up -d")
    print("=" * 60)


if __name__ == '__main__':
    main()
