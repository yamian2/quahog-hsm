#!/bin/sh
set -eu

script_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
. "$script_dir/versions.env"
prefix=${1:?Usage: build-dependencies.sh PREFIX WORK_DIRECTORY}
work=${2:?Usage: build-dependencies.sh PREFIX WORK_DIRECTORY}
component=${3:-all}
jobs=${BUILD_JOBS:-4}
mkdir -p "$prefix" "$work"
prefix=$(CDPATH= cd -- "$prefix" && pwd)
work=$(CDPATH= cd -- "$work" && pwd)
export LD_LIBRARY_PATH="$prefix/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export PKG_CONFIG_PATH="$prefix/lib/pkgconfig${PKG_CONFIG_PATH:+:$PKG_CONFIG_PATH}"

fetch()
{
    url=$1
    hash=$2
    name=$3
    if [ ! -f "$work/$name.tar.gz" ]; then
        curl --fail --location --retry 3 "$url" -o "$work/$name.tar.gz"
    fi
    printf '%s  %s\n' "$hash" "$work/$name.tar.gz" | sha256sum --check
    if [ ! -f "$work/$name/.archive-sha256" ] || [ "$(cat "$work/$name/.archive-sha256")" != "$hash" ]; then
        mkdir -p "$work/$name"
        tar -xzf "$work/$name.tar.gz" --strip-components=1 -C "$work/$name"
        printf '%s\n' "$hash" > "$work/$name/.archive-sha256"
    fi
}

if [ "$component" = all ] || [ "$component" = openssl ]; then
fetch "https://github.com/openssl/openssl/releases/download/openssl-$OPENSSL_VERSION/openssl-$OPENSSL_VERSION.tar.gz" \
    "$OPENSSL_SHA256" openssl
(
    cd "$work/openssl"
    ./Configure shared --prefix="$prefix" --libdir=lib --openssldir="$prefix/ssl" \
        "-Wl,-rpath,$prefix/lib"
    make -j"$jobs"
    make install_sw
)
mkdir -p "$prefix/share/licenses/openssl"
cp "$work/openssl/LICENSE.txt" "$prefix/share/licenses/openssl/"
fi

if [ "$component" = all ] || [ "$component" = symcrypt ]; then
fetch "https://codeload.github.com/microsoft/SymCrypt/tar.gz/$SYMCRYPT_COMMIT" \
    "$SYMCRYPT_SHA256" symcrypt
export SYMCRYPT_BRANCH=archive SYMCRYPT_COMMIT_HASH="$SYMCRYPT_COMMIT" SYMCRYPT_COMMIT_TIMESTAMP
cmake -S "$work/symcrypt" -B "$work/symcrypt-build" \
    -DCMAKE_BUILD_TYPE=Release -DSYMCRYPT_FIPS_BUILD=OFF \
    -DSYMCRYPT_FIPS_POSTPROCESS=OFF -DSYMCRYPT_UNIT_TESTS=ON
cmake --build "$work/symcrypt-build" --parallel "$jobs"
"$work/symcrypt-build/exe/symcryptunittest" noperftests
cp -P "$work/symcrypt-build/module/generic/"libsymcrypt.so* "$prefix/lib/"
mkdir -p "$prefix/include" "$prefix/share/licenses/symcrypt"
cp "$work/symcrypt/inc/"*.h "$prefix/include/"
cp "$work/symcrypt/LICENSE.txt" "$prefix/share/licenses/symcrypt/"
fi

if [ "$component" = all ] || [ "$component" = scossl ]; then
fetch "https://codeload.github.com/microsoft/SymCrypt-OpenSSL/tar.gz/$SCOSSL_COMMIT" \
    "$SCOSSL_SHA256" scossl
cmake -S "$work/scossl" -B "$work/scossl-build" \
    -DCMAKE_BUILD_TYPE=Release -DOPENSSL_ROOT_DIR="$prefix" \
    -DSYMCRYPT_ROOT_DIR="$work/symcrypt" -DCMAKE_PREFIX_PATH="$prefix" \
    -DCMAKE_INSTALL_PREFIX="$prefix" -DCMAKE_INSTALL_LIBDIR=lib \
    -DOPENSSL_PROVIDERS="$prefix/lib/ossl-modules" \
    -DCMAKE_INSTALL_RPATH="$prefix/lib" -DCMAKE_BUILD_RPATH="$prefix/lib"
cmake --build "$work/scossl-build" --target scossl_provider --parallel "$jobs"
cp "$work/scossl-build/SymCryptProvider/symcryptprovider.so" "$prefix/lib/ossl-modules/"
mkdir -p "$prefix/share/licenses/scossl"
cp "$work/scossl/LICENSE" "$prefix/share/licenses/scossl/"
fi
