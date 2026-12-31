#pragma once
#include <Arduino.h>
class Preferences {
public:
    bool begin(const char* name, bool readOnly) {
        name_ = name;
        return !readOnly || world.storage.count(name_);
    }
    size_t putString(const char*, const String& value) {
        world.storage[name_] = value.c_str();
        return value.length();
    }
    String getString(const char*) { return String(world.storage[name_].c_str()); }
    void end() {}

private:
    std::string name_;
};
