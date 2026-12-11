#include <stdio.h>
#include <string.h>
#include <openssl/err.h>
#include <openssl/evp.h>
#include <openssl/provider.h>

static int check_provider(const OSSL_PROVIDER *provider, const char *algorithm)
{
    const char *name = provider ? OSSL_PROVIDER_get0_name(provider) : NULL;
    if (!name || strcmp(name, "symcryptprovider") != 0)
    {
        fprintf(stderr, "%s did not select the SymCrypt provider\n", algorithm);
        ERR_print_errors_fp(stderr);
        return 0;
    }
    printf("%s: %s\n", algorithm, name);
    return 1;
}

int main(void)
{
    int ok = 1;
    const char *keys[] = {"ML-DSA-44", "ML-DSA-65", "ML-DSA-87",
                          "ML-KEM-512", "ML-KEM-768", "ML-KEM-1024"};
    for (size_t i = 0; i < sizeof(keys) / sizeof(keys[0]); ++i)
    {
        EVP_KEYMGMT *keymgmt = EVP_KEYMGMT_fetch(NULL, keys[i], NULL);
        ok &= check_provider(keymgmt ? EVP_KEYMGMT_get0_provider(keymgmt) : NULL, keys[i]);
        EVP_KEYMGMT_free(keymgmt);
    }
    EVP_SIGNATURE *signature = EVP_SIGNATURE_fetch(NULL, "ML-DSA-44", NULL);
    ok &= check_provider(signature ? EVP_SIGNATURE_get0_provider(signature) : NULL, "ML-DSA signature");
    EVP_SIGNATURE_free(signature);
    EVP_KEM *kem = EVP_KEM_fetch(NULL, "ML-KEM-512", NULL);
    ok &= check_provider(kem ? EVP_KEM_get0_provider(kem) : NULL, "ML-KEM encapsulation");
    EVP_KEM_free(kem);
    EVP_CIPHER *cipher = EVP_CIPHER_fetch(NULL, "AES-256-GCM", NULL);
    ok &= check_provider(cipher ? EVP_CIPHER_get0_provider(cipher) : NULL, "AES-256-GCM");
    EVP_CIPHER_free(cipher);
    EVP_MD *digest = EVP_MD_fetch(NULL, "SHA256", NULL);
    ok &= check_provider(digest ? EVP_MD_get0_provider(digest) : NULL, "SHA256");
    EVP_MD_free(digest);
    return ok ? 0 : 1;
}
