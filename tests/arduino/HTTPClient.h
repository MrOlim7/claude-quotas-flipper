/* Follows HTTPClient 2.0.17 for what a connection opened beforehand goes through. The real one is
   used by test_https.py. */
#pragma once
#include <WiFiClientSecure.h>
constexpr int HTTPC_DISABLE_FOLLOW_REDIRECTS = 0;
class HTTPClient {
public:
    struct Stream {
        size_t readBytes(char* data, size_t size) {
            const size_t count = std::min(size, world.body.size());
            memcpy(data, world.body.data(), count);
            return count;
        }
    };
    void setTimeout(uint32_t) {}
    void setFollowRedirects(int) {}
    void useHTTP10(bool) {}
    bool begin(WiFiClientSecure& client, const String& url) {
        const std::string text = url.c_str();
        const size_t start = text.find("://") + 3;
        const std::string host = text.substr(start, text.find_first_of(":/", start) - start);
        // As in beginInternal(): the host of a new HTTPClient is empty, so it always changes.
        if (host != host_ && client.connected()) client.stop();
        return prepare(client, host, text);
    }
    bool begin(WiFiClientSecure& client, const String& host, uint16_t port, const String& path,
               bool https) {
        return prepare(client, host.c_str(), std::string(https ? "https://" : "http://") + host.c_str() +
                                                 ":" + std::to_string(port) + path.c_str());
    }
    void addHeader(const char* name, const String& value) { world.headers[name] = value.c_str(); }
    int GET() {
        // As in connect(): a closed connection is opened again, with what the client itself knows.
        if (!client_->connected() && !client_->connect(host_.c_str())) return -1;
        world.requests++;
        return world.status;
    }
    int getSize() { return (int)world.body.size(); }
    Stream& getStream() { return stream_; }
    void end() { client_->stop(); }

private:
    bool prepare(WiFiClientSecure& client, const std::string& host, const std::string& url) {
        client_ = &client;
        host_ = host;
        world.url = url;
        world.headers.clear();
        return true;
    }
    WiFiClientSecure* client_ = nullptr;
    std::string host_;
    Stream stream_;
};
