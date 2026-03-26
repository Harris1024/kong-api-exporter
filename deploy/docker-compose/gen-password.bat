@echo off
REM 使用 Docker 生成 .htpasswd 文件 (Windows 版本)

set USER=%1
if "%USER%"=="" set USER=admin

set PASS=%2
if "%PASS%"=="" set PASS=admin123

echo Generating .htpasswd for user: %USER%

docker run --rm -i httpd:alpine htpasswd -nb %USER% %PASS% > nginx\.htpasswd

echo Generated nginx\.htpasswd
echo Username: %USER%
echo Password: %PASS%

REM 不能直接在批处理中做 base64，提示用户手动更新
echo.
echo Please manually generate the Basic Auth token:
echo Use Python: python -c "import base64; print(base64.b64encode(b'%USER%:%PASS%').decode())"
echo Or use an online Base64 encoder for "%USER%:%PASS%"
echo.
echo Then update the token in docker-compose.yml for kong-api-exporter!

echo.
echo Current .htpasswd content:
type nginx\.htpasswd
