"""Exercise an image over TLS in isolated containers; remove all test resources."""

import argparse
import json
import secrets
import subprocess
import time
import uuid


def docker(*args, payload=None, check=True, timeout=90):
    result = subprocess.run(
        ["docker", *args],
        input=payload.encode() if payload is not None else None,
        capture_output=True,
        timeout=timeout,
    )
    result.stdout = result.stdout.decode(errors="replace")
    result.stderr = result.stderr.decode(errors="replace")
    if check and result.returncode:
        raise RuntimeError(f"docker {' '.join(args)}\n{result.stdout}{result.stderr}")
    return result


def test_image(image):
    name = "quahog-test-" + uuid.uuid4().hex[:12]
    server = name + "-server"
    volumes = [name + suffix for suffix in ("-tokens", "-transport", "-auth")]
    tokens, transport, auth = volumes
    clients = []
    endpoint = None
    proxy = "/opt/softhsm/lib/libpkcs11-proxy.so"
    hardening = [
        "--read-only", "--tmpfs", "/tmp:mode=1777", "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges:true", "--ulimit", "memlock=-1",
    ]

    def mount(volume, target, readonly=False):
        return [
            "--mount",
            f"type=volume,source={volume},target={target}" + (",readonly" if readonly else ""),
        ]

    def client(*command, bad_psk=False, compare=False):
        client_name = name + "-client-" + uuid.uuid4().hex[:8]
        clients.append(client_name)
        env = [
            "-e", f"PKCS11_PROXY_SOCKET=tls://{endpoint}:2345",
            "-e", "PKCS11_TEST_PIN_FILE=/run/token-secrets/user-pin",
        ]
        if bad_psk:
            env += ["-e", "PKCS11_PROXY_TLS_PSK_FILE=/run/secrets/wrong.psk"]
        if compare:
            env += ["-e", "PKCS11_TEST_MODULE=/opt/softhsm/lib/softhsm/libsofthsm2.so"]
        return [
            "run", "--rm", "--name", client_name, "--network", name, *hardening,
            *mount(transport, "/run/secrets", True),
            *mount(auth, "/run/token-secrets", True),
            *mount(tokens, "/var/lib/softhsm", True),
            *env, "--entrypoint", command[0], image, *command[1:],
        ]

    def start_server(initialize):
        nonlocal endpoint
        args = [
            "run", "-d", "--name", server, "--network", name, *hardening,
            *mount(tokens, "/var/lib/softhsm"),
            *mount(transport, "/run/secrets", True),
        ]
        if initialize:
            args += [
                *mount(auth, "/run/token-secrets", True),
                "-e", "TOKEN_USER_PIN_FILE=/run/token-secrets/user-pin",
                "-e", "TOKEN_SO_PIN_FILE=/run/token-secrets/so-pin",
            ]
        docker(*args, image)
        endpoint = docker(
            "inspect", "--format", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}", server,
        ).stdout.strip()
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            state = json.loads(docker("inspect", "--format", "{{json .State}}", server).stdout)
            if not state["Running"]:
                break
            health = docker("exec", server, "/opt/softhsm/bin/healthcheck.sh", check=False, timeout=15)
            if health.returncode == 0:
                return
            time.sleep(1)
        logs = docker("logs", server, check=False)
        raise RuntimeError("Server did not become ready:\n" + logs.stdout + logs.stderr)

    def object_command(*args):
        return client(
            "sh", "-ec",
            'pin=$(cat /run/token-secrets/user-pin); '
            f'exec pkcs11-tool --module {proxy} --login --pin "$pin" "$@"',
            "sh", *args,
        )

    try:
        for socket, message in (
            ("tcp://0.0.0.0:2345", "must use TLS"),
            ("tls://0.0.0.0:2345", "nonempty TLS-PSK"),
        ):
            result = docker(
                "run", "--rm", "--network", "none",
                "-e", "PKCS11_DAEMON_SOCKET=" + socket, image, check=False,
            )
            if result.returncode == 0 or message not in result.stderr:
                raise RuntimeError("Startup accepted an insecure or unconfigured transport")

        docker("network", "create", "--internal", name)
        for volume in volumes:
            docker("volume", "create", volume)
        user_pin, so_pin = secrets.token_hex(16), secrets.token_hex(16)
        payload = "\n".join((
            "test-client:" + secrets.token_hex(32),
            "test-client:" + secrets.token_hex(32),
            user_pin, so_pin, secrets.token_hex(32), "",
        ))
        docker(
            "run", "--rm", "-i", "--network", "none", "--user", "0:0",
            *mount(transport, "/run/secrets"),
            *mount(auth, "/run/token-secrets"),
            "--entrypoint", "sh", image, "-ec",
            "umask 077; "
            "for file in /run/secrets/proxy.psk /run/secrets/wrong.psk "
            "/run/token-secrets/user-pin /run/token-secrets/so-pin /run/token-secrets/marker; do "
            'IFS= read -r value; printf "%s\\n" "$value" > "$file"; '
            'chown 10001:10001 "$file"; chmod 0400 "$file"; done',
            payload=payload,
        )
        start_server(initialize=True)
        print("TLS server ready with a new persistent token", flush=True)

        result = docker(*client(
            "/opt/softhsm/libexec/pkcs11-proxy-test", proxy, compare=True,
        ), timeout=180)
        print(result.stdout, end="", flush=True)

        bad = docker(
            *client("pkcs11-tool", "--module", proxy, "--list-slots", bad_psk=True),
            check=False, timeout=20,
        )
        if bad.returncode == 0:
            raise RuntimeError("Client with an incorrect TLS PSK was accepted")

        label = "proxy-persistence-test"
        docker(*object_command(
            "--write-object", "/run/token-secrets/marker", "--type", "data",
            "--label", label,
        ))
        docker("rm", "-f", server)
        start_server(initialize=False)
        docker(*client(
            "sh", "-ec",
            'pin=$(cat /run/token-secrets/user-pin); '
            f'pkcs11-tool --module {proxy} --login --pin "$pin" '
            f'--read-object --type data --label {label} --output-file /tmp/marker; '
            "cmp /tmp/marker /run/token-secrets/marker",
        ))
        print("Incorrect PSK rejected; token, PIN, and object survived server replacement", flush=True)
    finally:
        if clients:
            docker("rm", "-f", *clients, check=False)
        docker("rm", "-f", server, check=False)
        docker("network", "rm", name, check=False)
        for volume in volumes:
            docker("volume", "rm", volume, check=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", nargs="?", default="yamian2/quahog-hsm:local")
    test_image(parser.parse_args().image)
