# Docker Compose 部署示例

本目录提供一个完整的 docker-compose 部署示例，用于测试 kong-api-exporter 的 Basic Auth 功能。

## 组件说明

- **Kong 3.4.2 CE** (dbless 模式) - Kong API Gateway
- **Nginx** - 作为 Kong Admin API 的 Basic Auth 代理
- **kong-api-exporter-direct** - 直接连接 Kong Admin API (无认证，端口 9800)
- **kong-api-exporter-basicauth** - 通过 Nginx Basic Auth 连接 (端口 9801)

## 快速启动

### 1. 生成 .htpasswd 文件 (需要 Docker)

```bash
# Linux/Mac
./gen-password.sh admin admin123

# Windows
gen-password.bat admin admin123
```

或者手动用 Docker 生成：
```bash
docker run --rm -i httpd:alpine htpasswd -nb admin admin123 > nginx/.htpasswd
```

默认账号密码: `admin / admin123`
对应的 Basic Auth token: `YWRtaW46YWRtaW4xMjM=`

### 2. 构建 kong-api-exporter 镜像

```bash
cd ../..  # 回到项目根目录
docker build -t kong-api-exporter:local .
cd deploy/docker-compose
```

### 3. 启动所有服务

```bash
docker-compose up -d
```

### 4. 查看服务状态

```bash
docker-compose ps
```

## 访问端点

| 服务 | 端点 | 说明 |
|------|------|------|
| Kong Proxy | http://localhost:8000 | Kong 代理端口 |
| Kong Admin (直接) | http://localhost:8001 | Kong Admin API (无认证) |
| Kong Admin (Nginx) | http://localhost:8080 | Kong Admin API (需 Basic Auth) |
| Exporter (直接) | http://localhost:9800/metrics | 无认证方式的指标 |
| Exporter (Basic Auth) | http://localhost:9801/metrics | Basic Auth 方式的指标 |

## 测试验证

### 1. 测试直接连接 Kong

```bash
# 直接访问 Kong Admin API
curl http://localhost:8001/status

# 查看直接连接的 exporter 指标
curl http://localhost:9800/metrics
```

### 2. 测试 Nginx Basic Auth

```bash
# 使用用户名密码访问
curl -u admin:admin123 http://localhost:8080/status

# 使用 Basic Auth token 访问
curl -H "Authorization: Basic YWRtaW46YWRtaW4xMjM=" http://localhost:8080/status

# 不使用认证应该返回 401
curl -v http://localhost:8080/status
```

### 3. 测试 Basic Auth Exporter

```bash
# 查看通过 Basic Auth 的 exporter 指标
curl http://localhost:9801/metrics
```

### 4. 查看日志

```bash
# 查看所有日志
docker-compose logs -f

# 查看特定服务日志
docker-compose logs -f kong-api-exporter-basicauth
```

## 自定义配置

### 修改 Basic Auth 账号密码

1. 生成新的 .htpasswd:
```bash
# 方法1: 使用提供的脚本
./gen-password.sh myuser mypass

# 方法2: 直接用 Docker
docker run --rm -i httpd:alpine htpasswd -nb myuser mypass > nginx/.htpasswd
```

2. 生成新的 Basic Auth token:
```bash
# Linux/Mac
echo -n "myuser:mypass" | base64

# Windows (Python)
python -c "import base64; print(base64.b64encode(b'myuser:mypass').decode())"
```

3. 更新 `docker-compose.yml` 中 `kong-api-exporter-basicauth` 的 `KONG_ADMIN_BASIC_AUTH` 环境变量

4. 重启服务:
```bash
docker-compose up -d --force-recreate nginx kong-api-exporter-basicauth
```

### 修改 Kong 配置

编辑 `kong/kong.yml` 文件，然后重启 Kong:

```bash
docker-compose restart kong
```

## 环境变量参考

### kong-api-exporter 相关

| 变量 | 示例值 | 说明 |
|------|--------|------|
| `KONG_ADMIN_URL` | `http://nginx:80` | Kong Admin API 地址 |
| `KONG_ADMIN_BASIC_AUTH` | `YWRtaW46YWRtaW4xMjM=` | Basic Auth 的 base64 编码 |
| `KONG_ADMIN_TOKEN` | `your-token` | Kong Admin Token |
| `KONG_VERIFY_TLS` | `false` | 是否验证 TLS 证书 |
| `KONG_NO_PROXY` | `true` | 是否禁用代理 |
| `KONG_EXPORTER_PORT` | `9800` | 监听端口 |

## 故障排查

### Exporter 返回 401

检查:
1. `.htpasswd` 文件是否正确生成
2. Basic Auth token 是否正确 (注意不要有换行符)
3. Nginx 日志: `docker-compose logs nginx`

### 生成正确的 Basic Auth token

```python
# Python
import base64
token = base64.b64encode(b"admin:admin123").decode()
print(token)  # YWRtaW46YWRtaW4xMjM=
```

## 清理

```bash
# 停止并删除容器
docker-compose down

# 停止并删除容器及数据卷
docker-compose down -v

# 删除本地镜像
docker rmi kong-api-exporter:local
```
