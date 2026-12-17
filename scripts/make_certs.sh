#!/bin/sh
# Nora - self-signed CA and server certificate for LAN and DynDNS access.
# Result: certs/ca.crt (trust this once), certs/server.crt + server.key
# External DNS name: server.tls.external_domain in config/nora.json
# (NORA_DNS is used as a fallback when the config is unavailable).
set -eu

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$ROOT/certs"
CONFIG="$ROOT/config/nora.json"
IP="${NORA_LAN_IP:-}"
if [ -z "$IP" ] && [ -f "$CONFIG" ]; then
  IP=$(sed -n '/"tls"[[:space:]]*:/,/}/ s/.*"lan_ip"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' "$CONFIG" | head -n 1)
fi
if [ -z "$IP" ]; then
  if command -v powershell.exe >/dev/null 2>&1; then
    IP=$(powershell.exe -NoProfile -Command '$r = Get-NetRoute -AddressFamily IPv4 -DestinationPrefix "0.0.0.0/0" -ErrorAction SilentlyContinue | Sort-Object RouteMetric,InterfaceMetric | Select-Object -First 1; if ($r) { Get-NetIPAddress -InterfaceIndex $r.InterfaceIndex -AddressFamily IPv4 -ErrorAction SilentlyContinue | Where-Object { $_.IPAddress -ne "127.0.0.1" -and $_.IPAddress -notlike "169.254.*" } | Select-Object -First 1 -ExpandProperty IPAddress }' 2>/dev/null | tr -d '\r\n')
  fi
fi
if [ -z "$IP" ]; then
  echo "Nora: LAN-IP nicht ermittelbar. NORA_LAN_IP setzen oder server.tls.lan_ip in config/nora.json eintragen." >&2
  exit 1
fi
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
cat > openssl.cnf <<EOF
[ req ]
distinguished_name = dn
prompt = no

[ dn ]
CN = ${IP}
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
