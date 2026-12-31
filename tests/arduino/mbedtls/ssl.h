/* Only what relay_certificate.h names. The real library is used by test_certificate.cpp. */
#pragma once
#include <cstddef>
#include <cstdint>
#define MBEDTLS_ASN1_CONTEXT_SPECIFIC 0x80
#define MBEDTLS_X509_SAN_IP_ADDRESS 7
#define MBEDTLS_X509_EXT_SUBJECT_ALT_NAME (1 << 5)
#define MBEDTLS_X509_BADCERT_EXPIRED 0x01
#define MBEDTLS_X509_BADCERT_CN_MISMATCH 0x04
#define MBEDTLS_X509_BADCERT_NOT_TRUSTED 0x08
#define MBEDTLS_X509_BADCERT_FUTURE 0x0200
#define MBEDTLS_ERR_NET_RECV_FAILED -0x004C
#define MBEDTLS_ERR_NET_SEND_FAILED -0x004E
#define MBEDTLS_ERR_NET_CONN_RESET -0x0050
#define MBEDTLS_ERR_SSL_CONN_EOF -0x7280
#define MBEDTLS_ERR_SSL_TIMEOUT -0x6800
#define MBEDTLS_ERR_SSL_PEER_CLOSE_NOTIFY -0x7880
#define MBEDTLS_ERR_SSL_ALLOC_FAILED -0x7F00
struct mbedtls_x509_buf {
    int tag;
    size_t len;
    unsigned char* p;
};
struct mbedtls_x509_sequence {
    mbedtls_x509_buf buf;
    mbedtls_x509_sequence* next;
};
struct mbedtls_x509_crt {
    int ext_types;
    mbedtls_x509_sequence subject_alt_names;
};
typedef int (*mbedtls_verify)(void*, mbedtls_x509_crt*, int, uint32_t*);
struct mbedtls_ssl_config {
    mbedtls_verify verify;
    void* context;
};
inline void mbedtls_ssl_conf_verify(mbedtls_ssl_config* config, mbedtls_verify verify, void* context) {
    config->verify = verify;
    config->context = context;
}
