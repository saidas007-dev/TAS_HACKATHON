#!/usr/bin/env sh
set -eu

GATEWAY_URL="${NEXT_PUBLIC_GATEWAY_URL:-${VITE_GATEWAY_URL:-http://localhost:8000}}"

cat > /usr/share/nginx/html/config.js <<EOF
window.__RENTPI_CONFIG__ = {
  GATEWAY_URL: "${GATEWAY_URL}"
};
EOF
