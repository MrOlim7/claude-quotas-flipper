#pragma once
#include <WiFi.h>
#include <mbedtls/ssl.h>
struct sslclient_context {
    mbedtls_ssl_config ssl_conf;
};
class WiFiClientSecure {
public:
    WiFiClientSecure() : sslclient(new sslclient_context()) {}
    ~WiFiClientSecure() { delete sslclient; }
    void setTimeout(uint32_t) {}
    void setHandshakeTimeout(uint32_t) {}
    int connect(IPAddress, uint16_t, const char* host, const char* ca, const char*, const char*) {
        world.now += world.connectDelay;
        world.host = host;
        _lastError = world.connectResult;
        if (strncmp(ca, "-----BEGIN", 10) != 0) return 0;
        mbedtls_x509_crt certificate{};
        uint32_t flags = world.certificateFlags;
        sslclient->ssl_conf.verify(sslclient->ssl_conf.context, &certificate, 0, &flags);
        return world.connectResult == 0;
    }

protected:
    sslclient_context* sslclient;
    int _lastError = 0;
};
