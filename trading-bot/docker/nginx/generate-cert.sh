#!/bin/bash
# Generate self-signed TLS certificate for development.
# Run this ONCE before first docker compose up with HTTPS.
# For production, replace with real certificates from Let's Encrypt or your CA.

set -e

CERT_DIR="$(dirname "$0")/ssl"
mkdir -p "$CERT_DIR"

if [ -f "$CERT_DIR/server.crt" ] && [ -f "$CERT_DIR/server.key" ]; then
    echo "Certificates already exist in $CERT_DIR — skipping generation."
    echo "Delete them and re-run this script to regenerate."
    exit 0
fi

echo "Generating self-signed TLS certificate (valid for 365 days)..."
openssl req -x509 -nodes -days 365 \
    -newkey rsa:2048 \
    -keyout "$CERT_DIR/server.key" \
    -out "$CERT_DIR/server.crt" \
    -subj "/C=IN/ST=Maharashtra/L=Mumbai/O=TradingBot/OU=Dev/CN=localhost" \
    -addext "subjectAltName=DNS:localhost,IP:127.0.0.1"

chmod 600 "$CERT_DIR/server.key"
chmod 644 "$CERT_DIR/server.crt"

echo ""
echo "✓ Certificate generated:"
echo "  - $CERT_DIR/server.crt"
echo "  - $CERT_DIR/server.key"
echo ""
echo "Access the app at: https://localhost"
echo "NOTE: Browser will show a security warning for self-signed certs — this is expected in dev."
