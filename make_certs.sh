#!/usr/bin/env bash
# Create a throw-away ECDSA P-256 CA and server certificate (SAN: pqc.test, 127.0.0.1).
# Authentication is held constant across all key-exchange configurations.
set -euo pipefail
OPENSSL_BIN="${OPENSSL_BIN:-/opt/openssl-3.5.10/bin/openssl}"
export OPENSSL_CONF="${OPENSSL_CONF:-/dev/null}"  # install_sw ships no openssl.cnf
export LD_LIBRARY_PATH="$(dirname "$OPENSSL_BIN")/../lib:${LD_LIBRARY_PATH:-}"
OUT="${1:-certs}"; mkdir -p "$OUT"; cd "$OUT"
"$OPENSSL_BIN" ecparam -name prime256v1 -genkey -noout -out ca.key
"$OPENSSL_BIN" req -x509 -new -key ca.key -sha256 -days 3650 -subj "/CN=pqc-bench-ca" -addext "basicConstraints=critical,CA:TRUE" -addext "keyUsage=critical,keyCertSign,cRLSign" -out ca.pem
"$OPENSSL_BIN" ecparam -name prime256v1 -genkey -noout -out server.key
"$OPENSSL_BIN" req -new -key server.key -subj "/CN=pqc.test" -out server.csr
printf "subjectAltName=DNS:pqc.test,IP:127.0.0.1\nbasicConstraints=CA:FALSE\nkeyUsage=digitalSignature\nextendedKeyUsage=serverAuth\n" > ext.cnf
"$OPENSSL_BIN" x509 -req -in server.csr -CA ca.pem -CAkey ca.key -CAcreateserial -out server.pem -days 3650 -sha256 -extfile ext.cnf
rm -f server.csr ext.cnf ca.srl
echo "certificates written to $(pwd)"
