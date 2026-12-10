#!/usr/bin/env sh
# Tải dữ liệu bài Day 24 và dựng mock-data/world.json.
#   sh scripts/download_data.sh
#
# 1. Bộ case + phần bổ sung của khoá học (GitHub Releases): case-set.json, inputs/,
#    mock-data/supplement.json. Không có đáp án.
# 2. Bộ Olist gốc từ Kaggle (olistbr/brazilian-ecommerce) vào data/olist/.
# 3. Ghép hai phần thành mock-data/world.json (day24 build-world) và kiểm tra.
#
# Cần: .venv đã kích hoạt và đã `pip install -e ".[dev]"`; curl hoặc wget; unzip.
# Token Kaggle: https://www.kaggle.com/settings/api -> "Generate New Token" (xem README, Bước 0).
set -eu

DATA_VERSION="v2"
ASSET="day26-cases-${DATA_VERSION}.zip"
SHA256="4cc6a3072af3b3861f39dc15b097fc62b4fe7d33c31b3f5a14f904fa545843cd"
URL="https://github.com/VinUni-AI20k/K5-L3-Track3-Day24-MCP-A2A-AI-Gateway/releases/download/data-${DATA_VERSION}/${ASSET}"
KAGGLE_DATASET="olistbr/brazilian-ecommerce"

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OLIST_DIR="$ROOT/data/olist"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"; stty echo 2>/dev/null || true' EXIT INT TERM

fail() { echo "LỖI: $*" >&2; exit 1; }

command -v day24 >/dev/null 2>&1 || fail "chưa thấy lệnh day24. Kích hoạt .venv rồi chạy: python -m pip install -e \".[dev]\""
command -v unzip >/dev/null 2>&1 || fail "cần cài unzip."
if ! command -v kaggle >/dev/null 2>&1; then
  echo "Cài Kaggle CLI ..."
  python -m pip install -q "kaggle>=1.7" || fail "không cài được kaggle (python -m pip install kaggle)."
fi

# --- 1. Bộ case + phần bổ sung -----------------------------------------------------------
echo "[1/3] Tải ${ASSET} ..."
if command -v curl >/dev/null 2>&1; then
  curl -fsSL --retry 3 -o "$TMP/$ASSET" "$URL" || fail "không tải được $URL"
elif command -v wget >/dev/null 2>&1; then
  wget -q -O "$TMP/$ASSET" "$URL" || fail "không tải được $URL"
else
  fail "cần curl hoặc wget."
fi
if command -v sha256sum >/dev/null 2>&1; then
  ACTUAL="$(sha256sum "$TMP/$ASSET" | cut -d' ' -f1)"
else
  ACTUAL="$(shasum -a 256 "$TMP/$ASSET" | cut -d' ' -f1)"
fi
[ "$ACTUAL" = "$SHA256" ] || fail "sai mã SHA-256 (tệp hỏng hoặc sai phiên bản): $ACTUAL"
unzip -oq "$TMP/$ASSET" -d "$ROOT"
echo "      OK: case-set.json, inputs/, mock-data/supplement.json"

# --- 2. Olist từ Kaggle --------------------------------------------------------------------
have_olist() {
  for f in olist_orders_dataset.csv olist_order_items_dataset.csv \
           olist_order_payments_dataset.csv olist_customers_dataset.csv \
           olist_sellers_dataset.csv olist_products_dataset.csv; do
    [ -f "$OLIST_DIR/$f" ] || return 1
  done
}

has_saved_credentials() {
  [ -n "${KAGGLE_API_TOKEN:-}" ] || [ -n "${KAGGLE_KEY:-}" ] ||
    [ -f "${KAGGLE_CONFIG_DIR:-$HOME/.kaggle}/access_token" ] ||
    [ -f "${KAGGLE_CONFIG_DIR:-$HOME/.kaggle}/kaggle.json" ]
}

ask_token() {
  [ -t 0 ] || return 0   # không có bàn phím (CI): bỏ qua
  echo
  echo "      Nhập Kaggle API token (lấy ở https://www.kaggle.com/settings/api -> Generate New Token)."
  echo "      Token không hiện khi gõ/dán. Bấm Enter để bỏ qua và thử tải không cần token."
  printf "      Token: "
  stty -echo 2>/dev/null || true
  IFS= read -r TOKEN || TOKEN=""
  stty echo 2>/dev/null || true
  echo
  [ -n "$TOKEN" ] || return 0
  if printf '%s' "$TOKEN" | grep -Eq '^[0-9a-f]{32}$'; then
    # Key kiểu cũ (trong kaggle.json) cần thêm username.
    printf "      Kaggle username: "
    IFS= read -r KAGGLE_USERNAME
    KAGGLE_KEY="$TOKEN"
    export KAGGLE_USERNAME KAGGLE_KEY
  else
    KAGGLE_API_TOKEN="$TOKEN"
    export KAGGLE_API_TOKEN
    printf "      Lưu token vào ~/.kaggle/access_token để lần sau khỏi nhập? [y/N] "
    IFS= read -r SAVE || SAVE=""
    if [ "$SAVE" = "y" ] || [ "$SAVE" = "Y" ]; then
      mkdir -p "$HOME/.kaggle"
      (umask 077 && printf '%s' "$TOKEN" > "$HOME/.kaggle/access_token")
      echo "      Đã lưu (chỉ bạn đọc được). Không commit file này."
    fi
  fi
  unset TOKEN
}

if have_olist; then
  echo "[2/3] Đã có Olist trong data/olist/, bỏ qua bước tải."
else
  echo "[2/3] Tải Olist từ Kaggle ($KAGGLE_DATASET, ~43 MB, giấy phép CC BY-NC-SA 4.0) ..."
  has_saved_credentials || ask_token
  mkdir -p "$OLIST_DIR"
  if ! kaggle datasets download "$KAGGLE_DATASET" -p "$OLIST_DIR" --unzip -q; then
    echo "      Kaggle từ chối tải." >&2
    if [ -z "${KAGGLE_API_TOKEN:-}${KAGGLE_KEY:-}" ]; then
      ask_token
      kaggle datasets download "$KAGGLE_DATASET" -p "$OLIST_DIR" --unzip -q ||
        fail "vẫn không tải được. Kiểm tra token, hoặc tải tay (README, Bước 0) vào data/olist/."
    else
      fail "kiểm tra token (hết hạn? sai?), hoặc tải tay (README, Bước 0) vào data/olist/."
    fi
  fi
  have_olist || fail "data/olist/ thiếu file CSV của Olist sau khi tải."
  echo "      OK: data/olist/"
fi

# --- 3. Ghép ------------------------------------------------------------------------------
echo "[3/3] Ghép Olist + phần bổ sung -> mock-data/world.json ..."
cd "$ROOT"
day24 build-world --olist data/olist
day24 validate-inputs
