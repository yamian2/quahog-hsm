#!/bin/sh
set -eu
umask 077

fail()
{
    printf '%s\n' "$*" >&2
    exit 1
}

if [ "$#" -gt 0 ]; then
    exec "$@"
fi

: "${PKCS11_PROXY_TLS_PSK_FILE:=/run/secrets/proxy.psk}"
: "${PKCS11_DAEMON_SOCKET:=tls://0.0.0.0:2345}"
: "${TOKEN_AUTO_CREATE:=1}"
: "${TOKEN_LABEL:=SoftHSM}"
export PKCS11_PROXY_TLS_PSK_FILE PKCS11_DAEMON_SOCKET TOKEN_LABEL

case "$PKCS11_DAEMON_SOCKET" in
    tls://*) ;;
    *) fail "PKCS11_DAEMON_SOCKET must use TLS (tls://)." ;;
esac
[ -s "$PKCS11_PROXY_TLS_PSK_FILE" ] || fail "Mount a nonempty TLS-PSK file at $PKCS11_PROXY_TLS_PSK_FILE."
case "$TOKEN_AUTO_CREATE" in
    0|1) ;;
    *) fail "TOKEN_AUTO_CREATE must be 0 or 1." ;;
esac

provider-check
mkdir -p /var/lib/softhsm/tokens

slots=$(softhsm2-util --show-slots) || fail "Cannot read SoftHSM tokens."
if ! printf '%s\n' "$slots" | awk '
    /Label:/ {
        sub(/^.*Label:[[:space:]]*/, "");
        sub(/[[:space:]]*$/, "");
        if ($0 == ENVIRON["TOKEN_LABEL"]) found = 1;
    }
    END { exit !found; }
'; then
    [ "$TOKEN_AUTO_CREATE" = 1 ] || fail "Token does not exist and TOKEN_AUTO_CREATE=0."
    [ -n "${TOKEN_USER_PIN_FILE:-}" ] && [ -r "$TOKEN_USER_PIN_FILE" ] || fail "Set TOKEN_USER_PIN_FILE to a readable secret file."
    [ -n "${TOKEN_SO_PIN_FILE:-}" ] && [ -r "$TOKEN_SO_PIN_FILE" ] || fail "Set TOKEN_SO_PIN_FILE to a readable secret file."
    user_pin=$(cat "$TOKEN_USER_PIN_FILE")
    so_pin=$(cat "$TOKEN_SO_PIN_FILE")
    [ "${#user_pin}" -ge 4 ] && [ "${#user_pin}" -le 255 ] || fail "User PIN must contain 4 to 255 bytes."
    [ "${#so_pin}" -ge 4 ] && [ "${#so_pin}" -le 255 ] || fail "SO PIN must contain 4 to 255 bytes."
    softhsm2-util --init-token --free --label "$TOKEN_LABEL" --pin "$user_pin" --so-pin "$so_pin"
    unset user_pin so_pin
fi

exec pkcs11-daemon /opt/softhsm/lib/softhsm/libsofthsm2.so
