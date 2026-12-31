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
    bool begin(WiFiClientSecure&, const String& url) {
        world.url = url.c_str();
        world.headers.clear();
        return true;
    }
    void addHeader(const char* name, const String& value) { world.headers[name] = value.c_str(); }
    int GET() {
        world.requests++;
        return world.status;
    }
    int getSize() { return (int)world.body.size(); }
    Stream& getStream() { return stream_; }
    void end() {}

private:
    Stream stream_;
};
