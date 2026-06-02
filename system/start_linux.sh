#!/usr/bin/env bash
set -euo pipefail

PORT="${PORT:-9001}"
HOST="${HOST:-0.0.0.0}"
USE_PIP_MIRROR="${USE_PIP_MIRROR:-1}"
PIP_INDEX_URL="${PIP_INDEX_URL:-https://pypi.tuna.tsinghua.edu.cn/simple}"
PIP_TRUSTED_HOST="${PIP_TRUSTED_HOST:-pypi.tuna.tsinghua.edu.cn}"
DOWNLOAD_LOCAL_PYTHON="${DOWNLOAD_LOCAL_PYTHON:-1}"
PYTHON_DOWNLOAD_URL="${PYTHON_DOWNLOAD_URL:-}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$SCRIPT_DIR/backend"
FRONTEND_PUBLIC_DIR="$BACKEND_DIR/public"
VENV_DIR="$BACKEND_DIR/.venv"
DATA_DIR="$BACKEND_DIR/data"
STORAGE_DIR="$BACKEND_DIR/storage"
RUNTIME_DIR="$BACKEND_DIR/runtime"
LOCAL_PYTHON_DIR="$SCRIPT_DIR/python-linux"
PID_FILE="$RUNTIME_DIR/server.pid"
LOG_FILE="$RUNTIME_DIR/server.log"
PYTHON_BIN=""

print_step() {
  printf '\n%s\n' "$1"
}

valid_python() {
  local candidate="$1"
  [ -n "$candidate" ] && [ -x "$candidate" ] && "$candidate" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >/dev/null 2>&1
}

use_local_python_if_available() {
  local candidate
  for candidate in \
    "$LOCAL_PYTHON_DIR/bin/python3" \
    "$LOCAL_PYTHON_DIR/bin/python"
  do
    if valid_python "$candidate"; then
      PYTHON_BIN="$candidate"
      return 0
    fi
  done
  return 1
}

download_local_python() {
  local arch target_arch api_url asset_url tmp_dir archive

  if [ "$DOWNLOAD_LOCAL_PYTHON" = "0" ]; then
    return 1
  fi
  if ! command -v curl >/dev/null 2>&1 || ! command -v tar >/dev/null 2>&1; then
    return 1
  fi

  arch="$(uname -m)"
  case "$arch" in
    x86_64|amd64) target_arch="x86_64" ;;
    aarch64|arm64) target_arch="aarch64" ;;
    *)
      printf '当前系统架构暂不支持自动下载 Python：%s\n' "$arch"
      return 1
      ;;
  esac

  print_step "准备下载本地 Python 到：$LOCAL_PYTHON_DIR"
  if [ -n "$PYTHON_DOWNLOAD_URL" ]; then
    asset_url="$PYTHON_DOWNLOAD_URL"
  else
    api_url="https://api.github.com/repos/astral-sh/python-build-standalone/releases/latest"
    asset_url="$(
      curl -fsSL "$api_url" |
        awk -v arch="$target_arch" '
          /browser_download_url/ && $0 ~ arch "-unknown-linux-gnu" && $0 ~ /cpython-3\.12\./ && $0 ~ /install_only\.tar\.gz/ && $0 !~ /stripped/ {
            sub(/^.*"browser_download_url": "/, "");
            sub(/".*$/, "");
            print;
            exit;
          }
        '
    )"
  fi

  if [ -z "$asset_url" ]; then
    printf '没有找到可下载的 Linux Python，请检查网络后重试。\n'
    return 1
  fi

  tmp_dir="$(mktemp -d)"
  archive="$tmp_dir/python.tar.gz"
  printf '下载地址：%s\n' "$asset_url"
  curl -fL "$asset_url" -o "$archive"
  rm -rf "$LOCAL_PYTHON_DIR"
  tar -xzf "$archive" -C "$tmp_dir"
  if [ -d "$tmp_dir/python" ]; then
    mv "$tmp_dir/python" "$LOCAL_PYTHON_DIR"
  else
    rm -rf "$tmp_dir"
    printf 'Python 压缩包结构不符合预期。\n'
    return 1
  fi
  rm -rf "$tmp_dir"
  use_local_python_if_available
}

install_system_python() {
  local sudo_cmd
  if [ "$(id -u)" -eq 0 ]; then
    sudo_cmd=""
  elif command -v sudo >/dev/null 2>&1; then
    sudo_cmd="sudo"
  else
    printf '当前用户没有安装权限，请用 root 用户运行，或先安装 Python 3.10 以上版本。\n'
    return 1
  fi

  if command -v apt-get >/dev/null 2>&1; then
    $sudo_cmd apt-get update
    $sudo_cmd apt-get install -y python3 python3-venv python3-pip curl tar
    return
  fi
  if command -v dnf >/dev/null 2>&1; then
    $sudo_cmd dnf install -y python3 python3-pip curl tar
    return
  fi
  if command -v yum >/dev/null 2>&1; then
    $sudo_cmd yum install -y python3 python3-pip curl tar
    return
  fi
  if command -v zypper >/dev/null 2>&1; then
    $sudo_cmd zypper install -y python3 python3-pip curl tar
    return
  fi
  return 1
}

find_python() {
  local candidate

  if use_local_python_if_available; then
    return
  fi

  for candidate in \
    "$(command -v python3 2>/dev/null || true)" \
    "$(command -v python 2>/dev/null || true)"
  do
    if valid_python "$candidate"; then
      PYTHON_BIN="$candidate"
      return
    fi
  done

  print_step "准备安装 Python。"
  if install_system_python; then
    for candidate in \
      "$(command -v python3 2>/dev/null || true)" \
      "$(command -v python 2>/dev/null || true)"
    do
      if valid_python "$candidate"; then
        PYTHON_BIN="$candidate"
        return
      fi
    done
  fi

  if download_local_python; then
    return
  fi

  printf 'Python 准备失败，请先安装 Python 3.10 或更高版本后重试。\n'
  exit 1
}

pip_install() {
  if [ "$USE_PIP_MIRROR" = "0" ]; then
    "$VENV_DIR/bin/python" -m pip install --upgrade pip
    "$VENV_DIR/bin/pip" install -r "$BACKEND_DIR/requirements.txt"
    return
  fi

  print_step "使用 Python 依赖镜像：$PIP_INDEX_URL"
  "$VENV_DIR/bin/python" -m pip install --upgrade pip \
    -i "$PIP_INDEX_URL" \
    --trusted-host "$PIP_TRUSTED_HOST"
  "$VENV_DIR/bin/pip" install -r "$BACKEND_DIR/requirements.txt" \
    -i "$PIP_INDEX_URL" \
    --trusted-host "$PIP_TRUSTED_HOST"
}

port_pids() {
  local port="$1"
  if command -v lsof >/dev/null 2>&1; then
    lsof -tiTCP:"$port" -sTCP:LISTEN 2>/dev/null || true
    return
  fi
  if command -v fuser >/dev/null 2>&1; then
    fuser -n tcp "$port" 2>/dev/null | tr ' ' '\n' | awk 'NF'
    return
  fi
  if command -v ss >/dev/null 2>&1; then
    ss -ltnp 2>/dev/null | awk -v p=":$port" '
      $4 ~ p"$" {
        line = $0
        while (match(line, /pid=[0-9]+/)) {
          print substr(line, RSTART + 4, RLENGTH - 4)
          line = substr(line, RSTART + RLENGTH)
        }
      }
    '
  fi
}

wait_port_free() {
  local port="$1" i
  for i in $(seq 1 20); do
    if [ -z "$(port_pids "$port" | sort -u)" ]; then
      return 0
    fi
    sleep 0.2
  done
  return 1
}

release_port() {
  local port="$1" pids pid
  pids="$(port_pids "$port" | sort -u || true)"
  if [ -z "$pids" ]; then
    return
  fi

  print_step "停止占用端口 $port 的服务。"
  for pid in $pids; do
    if [ "$pid" != "$$" ] && kill -0 "$pid" >/dev/null 2>&1; then
      kill "$pid" >/dev/null 2>&1 || true
    fi
  done

  if wait_port_free "$port"; then
    return
  fi

  for pid in $pids; do
    if [ "$pid" != "$$" ] && kill -0 "$pid" >/dev/null 2>&1; then
      kill -9 "$pid" >/dev/null 2>&1 || true
    fi
  done
  wait_port_free "$port" || {
    printf '端口 %s 仍被占用，请先关闭占用进程后重试。\n' "$port"
    exit 1
  }
}

check_port() {
  if [ -n "$(port_pids "$PORT" | sort -u)" ]; then
    printf '端口 %s 仍被占用，请先关闭占用进程后重试。\n' "$PORT"
    exit 1
  fi
}

is_running() {
  [ -f "$PID_FILE" ] && kill -0 "$(cat "$PID_FILE")" >/dev/null 2>&1
}

prepare() {
  cd "$SCRIPT_DIR"
  mkdir -p "$DATA_DIR" "$STORAGE_DIR/uploads" "$STORAGE_DIR/examples" "$STORAGE_DIR/outputs" "$RUNTIME_DIR"

  if [ ! -d "$BACKEND_DIR/app" ]; then
    printf '未找到后端目录：%s\n' "$BACKEND_DIR"
    exit 1
  fi
  if [ ! -f "$FRONTEND_PUBLIC_DIR/index.html" ]; then
    printf '未找到页面文件：%s\n' "$FRONTEND_PUBLIC_DIR/index.html"
    exit 1
  fi

  find_python
  print_step "Python 已就绪：$("$PYTHON_BIN" --version)"

  if ! valid_python "$VENV_DIR/bin/python"; then
    rm -rf "$VENV_DIR"
    print_step "创建运行环境。"
    if ! "$PYTHON_BIN" -m venv "$VENV_DIR"; then
      print_step "补齐 Python 运行组件。"
      install_system_python || true
      find_python
      rm -rf "$VENV_DIR"
      "$PYTHON_BIN" -m venv "$VENV_DIR"
    fi
  fi

  if ! valid_python "$VENV_DIR/bin/python"; then
    printf '运行环境创建失败。\n'
    exit 1
  fi

  print_step "安装依赖。"
  pip_install
}

start_server() {
  if is_running; then
    stop_server
  fi

  prepare
  release_port "$PORT"
  check_port

  print_step "启动服务。"
  cd "$BACKEND_DIR"
  nohup "$VENV_DIR/bin/python" -m uvicorn app.main:app --host "$HOST" --port "$PORT" >"$LOG_FILE" 2>&1 &
  echo $! > "$PID_FILE"
  sleep 2

  if is_running; then
    printf '启动成功。\n'
    printf '访问地址：http://%s:%s\n' "$HOST" "$PORT"
    printf '日志位置：%s\n' "$LOG_FILE"
  else
    printf '启动失败，请查看日志：%s\n' "$LOG_FILE"
    tail -80 "$LOG_FILE" 2>/dev/null || true
    exit 1
  fi
}

stop_server() {
  if is_running; then
    kill "$(cat "$PID_FILE")"
    rm -f "$PID_FILE"
    printf '服务已停止。\n'
  else
    rm -f "$PID_FILE"
    printf '服务未运行。\n'
  fi
}

status_server() {
  if is_running; then
    printf '服务运行中：PID %s\n' "$(cat "$PID_FILE")"
  else
    printf '服务未运行。\n'
  fi
}

case "${1:-start}" in
  start)
    start_server
    ;;
  stop)
    stop_server
    ;;
  restart)
    stop_server
    start_server
    ;;
  status)
    status_server
    ;;
  logs)
    tail -f "$LOG_FILE"
    ;;
  *)
    printf '用法：./start_linux.sh start|stop|restart|status|logs\n'
    exit 1
    ;;
esac
