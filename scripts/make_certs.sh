#!/bin/sh
# Nora - self-signed CA and server certificate for LAN and DynDNS access.
# Result: certs/ca.crt (trust this once), certs/server.crt + server.key
# External DNS name: server.tls.external_domain in config/nora.json
# (NORA_DNS is used as a fallback when the config is unavailable).
set -eu

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$ROOT/certs"
IP="192.168.178.20"
CONFIG="$ROOT/config/nora.json"
DNS_EXTRA=""
if [ -f "$CONFIG" ]; then
  DNS_EXTRA=$(sed -n '/"tls"[[:space:]]*:/,/}/ s/.*"external_domain"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' "$CONFIG" | head -n 1)
fi
if [ -z "$DNS_EXTRA" ]; then
  DNS_EXTRA="${NORA_DNS:-}"
fi
SAN="IP:${IP},IP:127.0.0.1,DNS:localhost,DNS:nora.local"
if [ -n "$DNS_EXTRA" ]; then
  SAN="${SAN},DNS:${DNS_EXTRA}"
fi
mkdir -p "$OUT"
cd "$OUT"

# The bundled openssl on this machine looks for C:/OpenSSL/SSL/openssl.cnf,
# which does not exist; point it at a minimal config in certs/.
cat > openssl.cnf <<'EOF'
[ req ]
distinguished_name = dn
prompt = no

[ dn ]
CN = 192.168.178.20
O = Nora
EOF
OPENSSL_CONF="$OUT/openssl.cnf"
export OPENSSL_CONF

if [ ! -f ca.key ]; then
  openssl req -x509 -newkey rsa:4096 -days 3650 -nodes \
    -keyout ca.key -out ca.crt \
    -subj "/CN=Nora Local CA/O=Nora" \
    -addext "basicConstraints=critical,CA:TRUE" \
    -addext "keyUsage=critical,keyCertSign,cRLSign" 2>/dev/null
fi

cat > server.ext <<EOF
basicConstraints=CA:FALSE
keyUsage=critical,digitalSignature,keyEncipherment
extendedKeyUsage=serverAuth
subjectAltName=${SAN}
EOF

openssl req -newkey rsa:2048 -nodes -keyout server.key -out server.csr \
  -subj "/CN=${IP}/O=Nora" 2>/dev/null

openssl x509 -req -in server.csr -CA ca.crt -CAkey ca.key -CAcreateserial \
  -out server.crt -days 825 -sha256 -extfile server.ext 2>/dev/null

rm -f server.csr
chmod 600 ca.key server.key

echo "certificates written:"
openssl x509 -in server.crt -noout -subject -ext subjectAltName | sed 's/^/  /'
