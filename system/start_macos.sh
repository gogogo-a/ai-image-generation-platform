#!/usr/bin/env bash
set -euo pipefail

PORT="${PORT:-9000}"
HOST="${HOST:-127.0.0.1}"
PIP_INDEX_URL="${PIP_INDEX_URL:-https://pypi.tuna.tsinghua.edu.cn/simple}"
PIP_TRUSTED_HOST="${PIP_TRUSTED_HOST:-pypi.tuna.tsinghua.edu.cn}"
USE_PIP_MIRROR="${USE_PIP_MIRROR:-1}"
DOWNLOAD_LOCAL_PYTHON="${DOWNLOAD_LOCAL_PYTHON:-1}"
PYTHON_DOWNLOAD_URL="${PYTHON_DOWNLOAD_URL:-}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$SCRIPT_DIR/backend"
FRONTEND_PUBLIC_DIR="$BACKEND_DIR/public"
VENV_DIR="$BACKEND_DIR/.venv"
LOCAL_PYTHON_DIR="$SCRIPT_DIR/python"
PYTHON_BIN=""

print_step() {
  printf '\n%s\n' "$1"
}

clear_macos_verify_mark() {
  if command -v xattr >/dev/null 2>&1; then
    xattr -dr com.apple.quarantine "$SCRIPT_DIR" >/dev/null 2>&1 || true
  fi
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

valid_python() {
  local candidate="$1"
  [ -n "$candidate" ] && [ -x "$candidate" ] && "$candidate" -c "import sys; print(sys.version)" >/dev/null 2>&1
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
    arm64) target_arch="aarch64" ;;
    x86_64) target_arch="x86_64" ;;
    *)
      printf '当前芯片架构暂不支持自动下载 Python：%s\n' "$arch"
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
          /browser_download_url/ && $0 ~ arch "-apple-darwin" && $0 ~ /cpython-3\.12\./ && $0 ~ /install_only\.tar\.gz/ && $0 !~ /stripped/ {
            sub(/^.*"browser_download_url": "/, "");
            sub(/".*$/, "");
            print;
            exit;
          }
        '
    )"
    if [ -z "$asset_url" ]; then
      asset_url="$(
        curl -fsSL "$api_url" |
          awk -v arch="$target_arch" '
            /browser_download_url/ && $0 ~ arch "-apple-darwin" && $0 ~ /install_only\.tar\.gz/ && $0 !~ /stripped/ {
              sub(/^.*"browser_download_url": "/, "");
              sub(/".*$/, "");
              print;
              exit;
            }
          '
      )"
    fi
  fi

  if [ -z "$asset_url" ]; then
    printf '没有找到可下载的 macOS Python，请稍后重试或手动放入 python 目录。\n'
    return 1
  fi

  tmp_dir="$(mktemp -d)"
  archive="$tmp_dir/python.tar.gz"
  printf '下载地址：%s\n' "$asset_url"
  curl -fL "$asset_url" -o "$archive"

  rm -rf "$LOCAL_PYTHON_DIR"
  mkdir -p "$LOCAL_PYTHON_DIR"
  tar -xzf "$archive" -C "$tmp_dir"

  if [ -d "$tmp_dir/python" ]; then
    rm -rf "$LOCAL_PYTHON_DIR"
    mv "$tmp_dir/python" "$LOCAL_PYTHON_DIR"
  else
    printf 'Python 压缩包结构不符合预期。\n'
    rm -rf "$tmp_dir"
    return 1
  fi

  rm -rf "$tmp_dir"
  use_local_python_if_available
}

find_python() {
  local candidate
  if use_local_python_if_available; then
    return
  fi

  if download_local_python; then
    return
  fi

  for candidate in \
    /opt/homebrew/bin/python3 \
    /usr/local/bin/python3 \
    "$(command -v python3 2>/dev/null || true)"
  do
    if valid_python "$candidate"; then
      PYTHON_BIN="$candidate"
      return
    fi
  done

  print_step "未检测到 Python，准备安装。"
  if ! command -v brew >/dev/null 2>&1; then
    print_step "未检测到 Homebrew，准备安装 Homebrew。"
    /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
    if [ -x /opt/homebrew/bin/brew ]; then
      eval "$(/opt/homebrew/bin/brew shellenv)"
    elif [ -x /usr/local/bin/brew ]; then
      eval "$(/usr/local/bin/brew shellenv)"
    fi
  fi

  brew install python
  PYTHON_BIN="$(command -v python3)"
  if ! "$PYTHON_BIN" -c "import sys; print(sys.version)" >/dev/null 2>&1; then
    printf 'Python 安装后仍不可用，请检查本机 Python 环境。\n'
    exit 1
  fi
}

check_port() {
  local pid
  local selected_port=""

  for candidate in $(seq "$PORT" 10000); do
    pid="$(lsof -tiTCP:"$candidate" -sTCP:LISTEN || true)"
    if [ -z "$pid" ]; then
      selected_port="$candidate"
      break
    fi
    print_step "端口 $candidate 已被占用。"
    ps -p "$pid" -o pid=,comm= || true
  done

  if [ -n "$selected_port" ]; then
    PORT="$selected_port"
    return
  fi

  if [ -n "$pid" ]; then
    printf '9000 到 10000 端口都不可用，请先关闭占用进程后重试。\n'
    exit 1
  fi
}

main() {
  cd "$SCRIPT_DIR"
  clear_macos_verify_mark

  if [ ! -d "$BACKEND_DIR/app" ]; then
    printf '未找到后端目录：%s\n' "$BACKEND_DIR"
    exit 1
  fi

  if [ ! -f "$FRONTEND_PUBLIC_DIR/index.html" ]; then
    printf '未找到前端打包文件：%s\n' "$FRONTEND_PUBLIC_DIR/index.html"
    printf '请先确认 backend/public 目录存在。\n'
    exit 1
  fi

  find_python
  print_step "Python 已就绪：$("$PYTHON_BIN" --version)"

  if ! valid_python "$VENV_DIR/bin/python"; then
    rm -rf "$VENV_DIR"
    print_step "创建虚拟环境。"
    "$PYTHON_BIN" -m venv "$VENV_DIR"
  fi

  if ! valid_python "$VENV_DIR/bin/python"; then
    printf '虚拟环境创建失败，请检查 Python：%s\n' "$PYTHON_BIN"
    exit 1
  fi

  print_step "安装后端依赖。"
  pip_install

  check_port

  print_step "启动服务。"
  printf '访问地址：http://%s:%s\n' "$HOST" "$PORT"
  cd "$BACKEND_DIR"
  exec "$VENV_DIR/bin/python" -m uvicorn app.main:app --host "$HOST" --port "$PORT"
}

main "$@"
