# syntax=docker/dockerfile:1
ARG BASE_IMAGE=debian:trixie-slim@sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0
FROM ${BASE_IMAGE} AS dependencies

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential ca-certificates cmake curl libcppunit-dev libseccomp-dev \
    libsqlite3-dev perl pkg-config python3 && rm -rf /var/lib/apt/lists/*

ARG BUILD_JOBS=4
ENV BUILD_JOBS=${BUILD_JOBS} \
    PATH=/opt/softhsm/bin:${PATH} \
    LD_LIBRARY_PATH=/opt/softhsm/lib \
    PKG_CONFIG_PATH=/opt/softhsm/lib/pkgconfig
COPY container/build-dependencies.sh container/versions.env /src/container/
RUN --mount=type=cache,target=/build/dependencies,sharing=locked \
    sh /src/container/build-dependencies.sh /opt/softhsm /build/dependencies openssl
RUN --mount=type=cache,target=/build/dependencies,sharing=locked \
    sh /src/container/build-dependencies.sh /opt/softhsm /build/dependencies symcrypt
RUN --mount=type=cache,target=/build/dependencies,sharing=locked \
    sh /src/container/build-dependencies.sh /opt/softhsm /build/dependencies scossl

FROM dependencies AS softhsm-compiled
COPY container/openssl.cnf container/provider-check.c /src/container/
COPY container/entrypoint.sh container/test-entrypoint.py /src/container/
ENV OPENSSL_CONF=/src/container/openssl.cnf \
    OPENSSL_MODULES=/opt/softhsm/lib/ossl-modules
COPY --from=softhsm-source CMakeLists.txt config.h.in.cmake softhsm2.module.in LICENSE /src/softhsm/
COPY --from=softhsm-source cmake /src/softhsm/cmake
COPY --from=softhsm-source src /src/softhsm/src
RUN find /src/softhsm -name '*.sh' -exec sed -i 's/\r$//' {} +
RUN cmake -S /src/softhsm -B /build/softhsm \
        -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX=/opt/softhsm \
        -DCMAKE_INSTALL_LIBDIR=lib -DCMAKE_INSTALL_SYSCONFDIR=/etc \
        -DCMAKE_INSTALL_LOCALSTATEDIR=/var -DCMAKE_INSTALL_RPATH=/opt/softhsm/lib \
        -DOPENSSL_ROOT_DIR=/opt/softhsm -DWITH_CRYPTO_BACKEND=openssl \
        -DENABLE_MLDSA=ON -DENABLE_MLKEM=ON -DENABLE_P11_KIT=OFF \
        -DWITH_OBJECTSTORE_BACKEND_DB=ON -DBUILD_TESTS=ON \
    && cmake --build /build/softhsm --parallel "${BUILD_JOBS}"

FROM softhsm-compiled AS softhsm-builder
RUN ctest --test-dir /build/softhsm --output-on-failure \
    && cmake --install /build/softhsm \
    && python3 /src/container/test-entrypoint.py

FROM softhsm-builder AS builder
COPY --from=proxy-source CMakeLists.txt *.c *.h NOTICE COPYING COPYING.LIB USAGE /src/proxy/
COPY --from=proxy-source pkcs11 /src/proxy/pkcs11
COPY --from=proxy-source tests /src/proxy/tests
RUN cmake -S /src/proxy -B /build/proxy \
        -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX=/opt/softhsm \
        -DCMAKE_INSTALL_LIBDIR=lib -DCMAKE_INSTALL_RPATH=/opt/softhsm/lib \
        -DOPENSSL_ROOT_DIR=/opt/softhsm \
    && cmake --build /build/proxy --parallel "${BUILD_JOBS}" \
    && ctest --test-dir /build/proxy --output-on-failure \
    && cmake --install /build/proxy
RUN cc -std=c11 -Wall -Wextra -Werror /src/container/provider-check.c \
        -I/opt/softhsm/include -L/opt/softhsm/lib -Wl,-rpath,/opt/softhsm/lib \
        -lcrypto -o /opt/softhsm/bin/provider-check \
    && /opt/softhsm/bin/provider-check \
    && mkdir -p /opt/softhsm/share/licenses/softhsm \
    && cp /src/softhsm/LICENSE /opt/softhsm/share/licenses/softhsm/
COPY LICENSE /opt/softhsm/share/licenses/quahog-hsm/LICENSE

FROM ${BASE_IMAGE} AS runtime
ARG VERSION=local
ARG REVISION=unknown
LABEL org.opencontainers.image.title="Quahog HSM" \
    org.opencontainers.image.source="https://github.com/yamian2/quahog-hsm" \
    org.opencontainers.image.version="${VERSION}" \
    org.opencontainers.image.revision="${REVISION}" \
    org.opencontainers.image.description="Network SoftHSM with TLS-PSK, OpenSSL, SCOSSL and PQC support"
RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates libseccomp2 libsqlite3-0 libstdc++6 opensc tini \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 softhsm \
    && useradd --uid 10001 --gid softhsm --no-create-home --system softhsm \
    && install -d -o 10001 -g 10001 -m 0700 /var/lib/softhsm/tokens

COPY --from=builder /opt/softhsm /opt/softhsm
COPY container/openssl.cnf container/softhsm2.conf /etc/softhsm/
COPY --chmod=755 container/entrypoint.sh container/healthcheck.sh /opt/softhsm/bin/
ENV PATH=/opt/softhsm/bin:${PATH} \
    LD_LIBRARY_PATH=/opt/softhsm/lib \
    OPENSSL_CONF=/etc/softhsm/openssl.cnf \
    OPENSSL_MODULES=/opt/softhsm/lib/ossl-modules \
    SOFTHSM2_CONF=/etc/softhsm/softhsm2.conf \
    PKCS11_DAEMON_SOCKET=tls://0.0.0.0:2345 \
    PKCS11_PROXY_TLS_PSK_FILE=/run/secrets/proxy.psk
USER 10001:10001
EXPOSE 2345
VOLUME ["/var/lib/softhsm"]
HEALTHCHECK --interval=30s --timeout=10s --start-period=30s --retries=3 \
    CMD ["/opt/softhsm/bin/healthcheck.sh"]
ENTRYPOINT ["/usr/bin/tini", "--", "/opt/softhsm/bin/entrypoint.sh"]
