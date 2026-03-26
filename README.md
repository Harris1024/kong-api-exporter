# kong-api-exporter

面向生产环境的 Kong Admin API 资源导出器，提供 Prometheus 指标，覆盖 Kong 资源盘点、采集状态与健康检查。

## 核心能力

- 并发采集多个 Kong 资源端点，支持分页拉取
- 自动重试与指数退避，适配生产网络抖动
- 后台轮询缓存，Prometheus 抓取延迟稳定
- 端点独立成功策略，单端点失败不影响其他端点资源可用
- `/healthz` 与 `/readyz` 探针可直接用于 Kubernetes
- 可选 `/debug/snapshot` 运行态排障接口
- 端点失败输出结构化故障日志，便于日志平台检索和聚合
- 支持 TLS 校验、自定义 CA、双向证书、Admin Token、Basic Auth
- 支持 `KONG_ADMIN_TOKEN_FILE` 和 `KONG_ADMIN_BASIC_AUTH_FILE`，便于 K8s Secret 文件挂载与轮换
- 灵活的代理控制：支持禁用代理或自定义 HTTP/HTTPS 代理
- 自动遍历采集资源关联关系：upstream targets、service routes、plugin 绑定范围
- 支持 workspace 级采集

## 指标说明

- `kong_exporter_up`：最近一次全量采集是否成功
- `kong_exporter_last_scrape_duration_seconds`：最近一次全量采集耗时
- `kong_exporter_snapshot_age_seconds`：当前快照年龄
- `kong_resource_count{endpoint,workspace}`：每类资源数量
- `kong_endpoint_scrape_duration_seconds{endpoint,workspace}`：每个端点耗时
- `kong_endpoint_up{endpoint,workspace}`：端点级可用性
- `kong_endpoint_last_error{endpoint,workspace,error}`：端点最近错误时间戳
- `kong_endpoint_error_total{endpoint,workspace}`：端点累计错误次数
- `kong_resource_info{endpoint,id,workspace,...}`：逐资源清单

`kong_resource_info` 可用于满足“Prometheus 可获取全部 Kong 资源”的要求。默认暴露完整标签集合，包含 `name` 和 `tags`。

额外标签自动添加：
- **targets**: `target` (target地址), `weight` (权重), `upstream_id`, `upstream_name`
- **plugins**: `plugin_scope` (global/service/route), `service_id`, `service_name`, `route_id`, `route_name`
- **routes**: `service_id`, `service_name` (所属 service), `paths` (匹配路径，多个用 `|` 分隔)

## 快速启动

```bash
cd devops/kong-api-exporter
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m kong_api_exporter.main
```

默认监听 `0.0.0.0:9800`。

## 环境变量

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `KONG_ADMIN_URL` | `http://127.0.0.1:8001` | Kong Admin API 地址 |
| `KONG_ADMIN_TOKEN` | 空 | Kong RBAC Token |
| `KONG_ADMIN_TOKEN_FILE` | 空 | Token 文件路径，配置后优先读取 |
| `KONG_ADMIN_BASIC_AUTH` | 空 | Basic Auth 的 base64 编码值 |
| `KONG_ADMIN_BASIC_AUTH_FILE` | 空 | Basic Auth 文件路径，配置后优先读取 |
| `KONG_WORKSPACE` | 空 | Enterprise workspace |
| `KONG_VERIFY_TLS` | `true` | 是否校验证书 |
| `KONG_CA_CERT` | 空 | CA 证书路径 |
| `KONG_CLIENT_CERT` | 空 | 客户端证书路径 |
| `KONG_CLIENT_KEY` | 空 | 客户端私钥路径 |
| `KONG_NO_PROXY` | `false` | 禁用系统代理，true 时忽略环境代理设置 |
| `KONG_HTTP_PROXY` | 空 | HTTP 代理地址，如 `http://proxy:8080` |
| `KONG_HTTPS_PROXY` | 空 | HTTPS 代理地址，如 `http://proxy:8080` |
| `KONG_TIMEOUT_SECONDS` | `10` | 连接/读取统一超时基线 |
| `KONG_CONNECT_TIMEOUT_SECONDS` | `3` | 连接超时 |
| `KONG_READ_TIMEOUT_SECONDS` | `10` | 读取超时 |
| `KONG_EXPORTER_POLL_INTERVAL_SECONDS` | `30` | 后台采集周期 |
| `KONG_EXPORTER_MAX_RETRIES` | `3` | 请求重试次数 |
| `KONG_EXPORTER_BACKOFF_FACTOR` | `0.5` | 退避系数 |
| `KONG_EXPORTER_MAX_WORKERS` | `10` | 并发采集线程数 |
| `KONG_EXPORTER_QPS_LIMIT` | `0` | 全局请求 QPS，0 表示不限制 |
| `KONG_EXPORTER_REQUEST_JITTER_SECONDS` | `0` | 每次请求前抖动上限 |
| `KONG_EXPORTER_ENABLE_DEBUG_SNAPSHOT_ENDPOINT` | `false` | 开启 `/debug/snapshot` |
| `KONG_EXPORTER_ENABLE_RESOURCE_INFO` | `true` | 是否导出资源明细 |
| `KONG_EXPORTER_RESOURCE_INFO_INCLUDE_UPSTREAM_TARGETS` | `true` | 是否自动遍历所有 upstreams 获取每个 upstream 的 targets，导出每个 target 信息 |
| `KONG_EXPORTER_RESOURCE_ENDPOINTS` | `services,routes,consumers,plugins,upstreams,certificates,snis,ca_certificates,vaults` | 端点列表，逗号分隔。开启 `KONG_EXPORTER_RESOURCE_INFO_INCLUDE_UPSTREAM_TARGETS` 后，targets 会自动添加 |
| `KONG_EXPORTER_HOST` | `0.0.0.0` | 监听地址 |
| `KONG_EXPORTER_PORT` | `9800` | 监听端口 |
| `KONG_EXPORTER_READY_STALE_FACTOR` | `3` | 允许的快照陈旧倍数 |

## Docker

```bash
docker build -t kong-api-exporter:1.0.0 .
docker run --rm -p 9800:9800 \
  -e KONG_ADMIN_URL=http://kong-admin:8001 \
  -e KONG_ADMIN_TOKEN=your-token \
  kong-api-exporter:1.0.0
```

### 代理配置

容器环境存在系统代理时，可通过以下方式控制：

```bash
# 禁用代理（忽略系统代理设置）
docker run --rm -p 9800:9800 \
  -e KONG_ADMIN_URL=http://kong-admin:8001 \
  -e KONG_NO_PROXY=true \
  kong-api-exporter:1.0.0

# 或指定自定义代理
docker run --rm -p 9800:9800 \
  -e KONG_ADMIN_URL=http://kong-admin:8001 \
  -e KONG_HTTP_PROXY=http://your-proxy:8080 \
  -e KONG_HTTPS_PROXY=http://your-proxy:8080 \
  kong-api-exporter:1.0.0
```

### TLS 验证控制

使用自签名证书或开发环境时，可跳过 TLS 验证（类似 `curl -k`）：

```bash
# 跳过 TLS 证书验证（不推荐生产环境使用）
docker run --rm -p 9800:9800 \
  -e KONG_ADMIN_URL=https://kong-admin:8444 \
  -e KONG_VERIFY_TLS=false \
  kong-api-exporter:1.0.0

# 使用自定义 CA 证书验证
docker run --rm -p 9800:9800 \
  -e KONG_ADMIN_URL=https://kong-admin:8444 \
  -e KONG_CA_CERT=/path/to/ca.crt \
  -v /local/ca.crt:/path/to/ca.crt \
  kong-api-exporter:1.0.0
```

## Kubernetes

直接使用 `deploy/kubernetes.yaml`、`deploy/servicemonitor.yaml` 与 `deploy/prometheusrule.yaml`。

## 故障日志格式

端点采集失败时会输出 JSON 格式日志，字段包含 `event`、`endpoint`、`error_type`、`error_message`、`error_total`、`captured_at`、`traceback`。

## 质量校验

```bash
pip install -r requirements.txt -r requirements-dev.txt
ruff check .
mypy kong_api_exporter
pytest -q
```
