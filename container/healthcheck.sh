#!/bin/sh
set -eu
export PKCS11_PROXY_SOCKET="${PKCS11_HEALTHCHECK_SOCKET:-tls://127.0.0.1:2345}"
exec pkcs11-tool --module /opt/softhsm/lib/libpkcs11-proxy.so --list-slots
