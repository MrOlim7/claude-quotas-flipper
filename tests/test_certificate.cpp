// Real TLS handshakes with the Mbed TLS version and the certificate check of the Devboard.
// Built and driven by test_certificate.py. Usage: test_certificate PORT HOST CA_FILE
#include "relay_certificate.h"
#include <cstdio>
#include <mbedtls/ctr_drbg.h>
#include <mbedtls/entropy.h>

int main(int argc, char** argv) {
    if (argc != 4) return 2;
    mbedtls_net_context socket;
    mbedtls_ssl_context tls;
    mbedtls_ssl_config config;
    mbedtls_x509_crt ca;
    mbedtls_entropy_context entropy;
    mbedtls_ctr_drbg_context random;
    mbedtls_net_init(&socket);
    mbedtls_ssl_init(&tls);
    mbedtls_ssl_config_init(&config);
    mbedtls_x509_crt_init(&ca);
    mbedtls_entropy_init(&entropy);
    mbedtls_ctr_drbg_init(&random);

    CertificateCheck check;
    check.hasAddress = parseAddress(argv[2], check.address);
    // The same order as in the firmware: the framework sets the defaults after the check.
    mbedtls_ssl_conf_verify(&config, checkCertificate, &check);
    if (mbedtls_ctr_drbg_seed(&random, mbedtls_entropy_func, &entropy, nullptr, 0) != 0 ||
        mbedtls_ssl_config_defaults(&config, MBEDTLS_SSL_IS_CLIENT, MBEDTLS_SSL_TRANSPORT_STREAM,
                                    MBEDTLS_SSL_PRESET_DEFAULT) != 0 ||
        mbedtls_x509_crt_parse_file(&ca, argv[3]) != 0 ||
        mbedtls_net_connect(&socket, "127.0.0.1", argv[1], MBEDTLS_NET_PROTO_TCP) != 0) {
        return 2;
    }
    mbedtls_ssl_conf_authmode(&config, MBEDTLS_SSL_VERIFY_REQUIRED);
    mbedtls_ssl_conf_ca_chain(&config, &ca, nullptr);
    mbedtls_ssl_conf_rng(&config, mbedtls_ctr_drbg_random, &random);
    if (mbedtls_ssl_set_hostname(&tls, argv[2]) != 0 || mbedtls_ssl_setup(&tls, &config) != 0) {
        return 2;
    }
    mbedtls_ssl_set_bio(&tls, &socket, mbedtls_net_send, mbedtls_net_recv, nullptr);

    int result;
    do {
        result = mbedtls_ssl_handshake(&tls);
    } while (result == MBEDTLS_ERR_SSL_WANT_READ || result == MBEDTLS_ERR_SSL_WANT_WRITE);
    if (result == 0) {
        printf("ok\n");
    } else {
        printf("error %u %s\n", static_cast<unsigned>(connectionError(result, check.problems)),
               check.problems ? certificateProblem(check.problems) : "-");
    }

    mbedtls_ssl_free(&tls);
    mbedtls_ssl_config_free(&config);
    mbedtls_x509_crt_free(&ca);
    mbedtls_ctr_drbg_free(&random);
    mbedtls_entropy_free(&entropy);
    mbedtls_net_free(&socket);
    return 0;
}
