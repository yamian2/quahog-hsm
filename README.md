# Quahog HSM

Quahog HSM packages our SoftHSM and PKCS#11 proxy forks as a Linux container.
It builds SoftHSM with the **OpenSSL backend**, loads the SCOSSL SymCrypt
provider, and exposes PKCS#11 over TLS-PSK. This is a PKCS#11 network service,
not an HTTP API. Clients load `libpkcs11-proxy.so` instead of the SoftHSM library.

## Repository boundaries

| Repository | Responsibility |
| --- | --- |
| [yamian2/SoftHSMv2](https://github.com/yamian2/SoftHSMv2) | PKCS#11 implementation and cryptographic integration with OpenSSL, SCOSSL, SymCrypt, and PQC algorithms |
| [yamian2/pkcs11-proxy](https://github.com/yamian2/pkcs11-proxy) | Proxy client/daemon, wire protocol, and remote ML-DSA/ML-KEM support |
| [yamian2/quahog-hsm](https://github.com/yamian2/quahog-hsm) | Docker image, dependency versions, runtime configuration, deployment, and container lifecycle tests |

`sources/SoftHSMv2` and `sources/pkcs11-proxy` are Git submodules pinned to
specific commits, not copied source trees. Make algorithm/provider changes
upstream in our SoftHSM fork and protocol changes in our proxy fork, then
update the corresponding submodule commit here.

The builder pins and verifies the OpenSSL, SymCrypt, and SCOSSL source archives
in `container/versions.env`. It builds SymCrypt without FIPS mode: this image is **not a
FIPS-validated product**. SCOSSL is preferred for provider-based operations;
OpenSSL's default provider remains available for operations SCOSSL does not
implement. Loading SCOSSL does not convert legacy OpenSSL low-level calls into
SymCrypt operations. The startup provider check requires all ML-DSA and ML-KEM
key managers, their signature/KEM implementations, AES-GCM, and SHA-256 to
resolve to SCOSSL rather than silently falling back.
SCOSSL does not implement deterministic ML-DSA signing. When explicitly
requested, SoftHSM selects OpenSSL's default implementation for that operation,
preserving deterministic signatures and existing test-vector compatibility.
Other compatibility exceptions use the default provider for arbitrary DH
groups, raw unpadded RSA signatures, RSA-MD5 signatures, and RSA OAEP/PSS with
differing message/MGF1 hashes.
These operations are part of SoftHSM's existing API but are not all supported
by SCOSSL. Supported RSA, EC, symmetric, digest, and hedged PQC operations can
still use SCOSSL.

## Build

Use a Linux Docker engine (including Docker Desktop's Linux-container mode).
Docker BuildKit/buildx with named build contexts is required. Clone this
repository with its pinned source dependencies:

```powershell
git clone --recurse-submodules https://github.com/yamian2/quahog-hsm.git
```

From the `quahog-hsm` directory in PowerShell:

```powershell
docker buildx build --load --build-context softhsm-source=.\sources\SoftHSMv2 --build-context proxy-source=.\sources\pkcs11-proxy -f .\container\Dockerfile -t yamian2/quahog-hsm:local .
```

For an existing clone, run `git submodule update --init --recursive` first.
The extended proxy uses wire protocol v4; stock upstream clients are not
wire-compatible. Use the matching client and server built from the pinned
proxy commit. Published builds must use clean submodules at the recorded
commits. No credentials, Windows build products, or existing tokens are
needed in the image.

Build-time checks run the SymCrypt functional tests, SoftHSM CTest suite, proxy
CTest suite, and provider selection check. The runtime contains no compiler.
It runs as UID/GID `10001`, listens on TLS port `2345`, and stores tokens under
`/var/lib/softhsm` on a volume.

## Configure and run

Create these three secret files under the ignored `secrets`
directory, using your secret-management tool:

| File | Contents |
| --- | --- |
| `proxy.psk` | `client-identity:hexadecimal-pre-shared-key` (at least 32 random key bytes) |
| `user-pin` | Token user PIN, 4 to 255 bytes |
| `so-pin` | Token security-officer PIN, 4 to 255 bytes |

Make the mounted files readable by UID `10001` in the container; restrict access
on the host. There are deliberately no built-in test PINs or shared TLS keys.

```powershell
docker compose -f .\container\compose.yaml up --build -d
```

The Compose configuration binds only `127.0.0.1:2345`. For remote clients,
explicitly change the binding and configure the host firewall. The PSK
authenticates the transport; the token user PIN authorizes token login.
This does not provide per-operation or per-key application authorization.

The first startup creates a token named `SoftHSM` from the PIN files. Subsequent
starts reuse it without changing its PINs. `TOKEN_LABEL` selects a different
label; `TOKEN_AUTO_CREATE=0` requires an already provisioned token.
`SOFTHSM2_CONF` may point to a mounted configuration to use the compiled SQLite
backend instead of file storage. Keep its token directory on the persistent
volume. Never delete that volume unless you intend to delete its keys.

Client environment:

| Variable | Value |
| --- | --- |
| `PKCS11_PROXY_SOCKET` | `tls://server-hostname:2345` |
| `PKCS11_PROXY_TLS_PSK_FILE` | Path to the client's TLS-PSK file |

Use the proxy's PKCS#11 interface discovery for 3.2 APIs such as
`C_EncapsulateKey` and `C_DecapsulateKey`. A proxy cannot add algorithms or
functions the selected SoftHSM backend does not implement. In particular,
composite ML-DSA source classes in the direct SymCrypt backend are not evidence
of a corresponding registered OpenSSL-backend PKCS#11 mechanism.

## Exercise the complete image

With the same Linux Docker engine selected:

```powershell
python .\container\test-image.py yamian2/quahog-hsm:local
```

The test creates an isolated internal network and temporary volumes, generates
random test credentials, and runs a separate TLS client. It compares the local
and remote mechanism inventories, exercises all three ML-DSA and ML-KEM
parameter sets plus AES-GCM, RSA-OAEP/PSS, and ECDH, rejects an incorrect PSK,
and replaces the server to check that its token, PIN, and a stored object
persist without mounting the initialization PIN files. It removes its test
containers, network, and volumes afterward; existing tokens are never used.

## Inspect

```powershell
docker compose -f .\container\compose.yaml exec softhsm provider-check
```

```powershell
docker compose -f .\container\compose.yaml logs softhsm
```

The health check enumerates slots through the **TLS proxy**, not merely the
local SoftHSM library. SoftHSM remains software running on the container host;
containerization does not give it a physical HSM's protection against a host
administrator.

## Prebuilt image archive

Docker image archives are attached to this repository's
[GitHub releases](https://github.com/yamian2/quahog-hsm/releases), rather than
committed as large Git blobs. Download `quahog-hsm.tar` and its `SHA256SUMS`
file from the same release. Each release records the packaging and pinned
source commits. Compare the archive's SHA-256 with that file before loading:

```powershell
Get-FileHash .\artifacts\quahog-hsm.tar -Algorithm SHA256
```

```powershell
docker load -i .\artifacts\quahog-hsm.tar
```

The initial archive provides the `yamian2/quahog-hsm:0.1.0` and
`yamian2/quahog-hsm:local` image tags. Release builds set the Docker build
arguments `VERSION` and `REVISION` to record their version and packaging
commit in the image's OCI labels.
After creating the secret files, start an already loaded image without rebuilding:

```powershell
docker compose -f .\container\compose.yaml up -d --no-build
```

## Licenses

The packaging retains the SoftHSM BSD-2-Clause license in `LICENSE`.
Each source submodule retains its own license. The image includes notices
for SoftHSM, the proxy, OpenSSL, SymCrypt, SCOSSL, and this packaging under
`/opt/softhsm/share/licenses`.
