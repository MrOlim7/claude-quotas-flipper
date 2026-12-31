#ifndef CLAUDE_QUOTAS_RELAY_CERTIFICATE_H
#define CLAUDE_QUOTAS_RELAY_CERTIFICATE_H

#include <cstdint>
#include <cstring>
#include <mbedtls/net_sockets.h>
#include <mbedtls/oid.h>
#include <mbedtls/ssl.h>
#include <mbedtls/x509_crt.h>
#include "relay_protocol.h"

// Needs Mbed TLS but not Arduino: tests/test_certificate.cpp makes real handshakes with it.

// Mbed TLS 2.28, the version of this framework, compares the expected host with the DNS names of a
// certificate only. It skips the IP addresses, so a correct certificate made for an address is
// refused with "CN mismatch". RFC 5280 stores the address as 4 bytes in the same list: this check
// does the missing comparison, and nothing else. The issuer, signature, dates and key usage are
// still verified by Mbed TLS, and the handshake still fails when any problem is left.
struct CertificateCheck {
    bool hasAddress = false;  // The relay is reached by IP address, not by name.
    uint8_t address[4] = {};
    uint32_t problems = 0;    // MBEDTLS_X509_BADCERT_* values that were left.
};

inline bool namesAddress(const mbedtls_x509_crt& certificate, const uint8_t (&address)[4]) {
    constexpr int kIpAddressName = MBEDTLS_ASN1_CONTEXT_SPECIFIC | MBEDTLS_X509_SAN_IP_ADDRESS;
    if (!(certificate.ext_types & MBEDTLS_X509_EXT_SUBJECT_ALT_NAME)) return false;
    for (const mbedtls_x509_sequence* name = &certificate.subject_alt_names; name;
         name = name->next) {
        if (name->buf.tag == kIpAddressName && name->buf.len == sizeof(address) &&
            memcmp(name->buf.p, address, sizeof(address)) == 0) {
            return true;
        }
    }
    return false;
}

// For mbedtls_ssl_conf_verify(). Called for each certificate of the chain, 0 being the server.
inline int checkCertificate(void* context, mbedtls_x509_crt* certificate, int depth,
                            uint32_t* flags) {
    CertificateCheck& check = *static_cast<CertificateCheck*>(context);
    if (depth == 0 && check.hasAddress && namesAddress(*certificate, check.address)) {
        *flags &= ~static_cast<uint32_t>(MBEDTLS_X509_BADCERT_CN_MISMATCH);
    }
    check.problems |= *flags;
    return 0;
}

// Word used in the USB test for the first problem worth fixing.
inline const char* certificateProblem(uint32_t problems) {
    if (problems & MBEDTLS_X509_BADCERT_NOT_TRUSTED) return "untrusted";
    if (problems & MBEDTLS_X509_BADCERT_EXPIRED) return "expired";
    if (problems & MBEDTLS_X509_BADCERT_FUTURE) return "future";
    if (problems & MBEDTLS_X509_BADCERT_CN_MISMATCH) return "name";
    return "other";
}

// `result` is what the TLS connection returned: -1 for the socket and the timeouts.
inline BoardError connectionError(int result, uint32_t problems) {
    if (problems) return BoardError::Certificate;
    switch (result) {
    case -1:
    case MBEDTLS_ERR_NET_RECV_FAILED:
    case MBEDTLS_ERR_NET_SEND_FAILED:
    case MBEDTLS_ERR_NET_CONN_RESET:
    case MBEDTLS_ERR_SSL_CONN_EOF:
    case MBEDTLS_ERR_SSL_TIMEOUT:
    case MBEDTLS_ERR_SSL_PEER_CLOSE_NOTIFY:
    case MBEDTLS_ERR_SSL_ALLOC_FAILED:
        return BoardError::Relay;
    default:
        return BoardError::Answer;
    }
}

#endif
