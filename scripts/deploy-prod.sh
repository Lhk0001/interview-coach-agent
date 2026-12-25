#!/usr/bin/env bash
# 一键发布到生产服务器（本地打包 → scp 上传 → 远端解压替换 → 重建容器）
#
# 用法（本地 Git Bash，仓库根目录执行）：
#   bash scripts/deploy-prod.sh
#   SERVER=101.33.116.96 bash scripts/deploy-prod.sh
#
# 可选环境变量：
#   SERVER      服务器公网 IP（默认 101.33.116.96）
#   SSH_USER    SSH 登录用户（默认 ubuntu）
#   APP_DIR     服务器上的项目目录（默认 /opt/interview-coach）
#   HEALTH_URL  发布后健康检查地址（默认 http://$SERVER/api/health）
#   SKIP_HEALTH 设为 1 跳过健康检查
#
# 说明：
#   - 只发布「已提交」的代码（等价于 git archive HEAD），工作区有未提交改动会拒绝执行
#   - 保留服务器上的 .env、Docker 数据卷（mysql-data / app-data / app-logs / caddy-*）
#   - 旧版本目录会备份到服务器 /tmp/interview-coach-agent.old（重启后可能被清理）
#   - 建议先配置 SSH 免密，避免每次输入两次密码：ssh-copy-id ubuntu@服务器IP

set -euo pipefail

SERVER="${SERVER:-101.33.116.96}"
SSH_USER="${SSH_USER:-ubuntu}"
APP_DIR="${APP_DIR:-/opt/interview-coach}"
HEALTH_URL="${HEALTH_URL:-http://${SERVER}/api/health}"
COMPOSE_FILE="docker-compose.prod.yml"

cd "$(dirname "$0")/.."

if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
  echo "✗ 工作区有未提交的改动，请先 git commit（或 git stash）后再发布："
  git status --short --untracked-files=no
  exit 1
fi

REV="$(git rev-parse --short HEAD)"
SUBJECT="$(git log -1 --pretty=%s)"
echo "==> 打包 $REV  $SUBJECT"
PKG="$(mktemp -t interview-coach-XXXXXX.tar.gz)"
trap 'rm -f "$PKG"' EXIT
git archive --format=tar.gz --prefix=interview-coach-agent/ -o "$PKG" HEAD

echo "==> 上传到 ${SSH_USER}@${SERVER}:/tmp/update.tar.gz"
ssh "${SSH_USER}@${SERVER}" "rm -f /tmp/update.tar.gz"
scp -q "$PKG" "${SSH_USER}@${SERVER}:/tmp/update.tar.gz"

echo "==> 远端解压替换并重建（保留 .env 与数据卷）"
ssh "${SSH_USER}@${SERVER}" "APP_DIR='${APP_DIR}' COMPOSE_FILE='${COMPOSE_FILE}' bash -s" <<'REMOTE'
set -euo pipefail

# 当前用户无 docker 权限（未加入 docker 组）时自动改用免密 sudo
SUDO=""
if ! docker info >/dev/null 2>&1; then
  if sudo -n true >/dev/null 2>&1; then
    SUDO="sudo -n"
  else
    echo "✗ 当前用户无 docker 权限，且 sudo 需要密码；请把用户加入 docker 组或配置免密 sudo" >&2
    exit 1
  fi
fi

if [ ! -f "$APP_DIR/.env" ]; then
  echo "✗ 服务器上缺少 $APP_DIR/.env，请先按 docs/deployment.md 配置" >&2
  exit 1
fi

$SUDO rm -rf /tmp/interview-coach-agent /tmp/update-extract
$SUDO mkdir -p /tmp/update-extract
$SUDO tar xzf /tmp/update.tar.gz -C /tmp/update-extract
NEW_DIR=/tmp/update-extract/interview-coach-agent

# 把现有 .env 带进新目录（新目录里只有 .env.production.example 模板）
$SUDO cp "$APP_DIR/.env" "$NEW_DIR/.env"
$SUDO chmod 600 "$NEW_DIR/.env"

if [ -d "$APP_DIR" ]; then
  $SUDO rm -rf /tmp/interview-coach-agent.old
  $SUDO mv "$APP_DIR" /tmp/interview-coach-agent.old
fi
$SUDO mv "$NEW_DIR" "$APP_DIR"
$SUDO rm -rf /tmp/update-extract /tmp/update.tar.gz

cd "$APP_DIR"
$SUDO docker compose -f "$COMPOSE_FILE" up -d --build
$SUDO docker image prune -f >/dev/null
$SUDO docker compose -f "$COMPOSE_FILE" ps
REMOTE

if [ "${SKIP_HEALTH:-0}" != "1" ]; then
  echo "==> 健康检查 ${HEALTH_URL}"
  for i in 1 2 3 4 5 6 7 8 9 10; do
    if curl -fsS --max-time 5 "$HEALTH_URL"; then
      echo
      echo "✓ 发布完成（$REV）"
      exit 0
    fi
    echo "    等待服务就绪... ($i/10)"
    sleep 3
  done
  echo "✗ 健康检查未通过，请登录服务器查看日志：docker compose -f $COMPOSE_FILE logs --tail=100 app" >&2
  exit 1
fi
echo "✓ 发布完成（$REV）"
