import json
from lexer import tokenize
from scorpion_ast import ASTBuilder
from refine_ast import ASTRefiner

CPP_RUNTIME_BASE = r"""#include <Arduino.h>
#include <stdint.h>
#include <stddef.h>
#include <math.h>
#include <array>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>

#define DIGITAL 0
#define ANALOG 1

inline void _ensure_serial() {
    static bool initialized = false;
    if (!initialized) {
        Serial.begin(115200);
        initialized = true;
    }
}

template<typename T>
inline void print(T val) {
    _ensure_serial();
    Serial.println(String(val));
}

inline void print() {
    _ensure_serial();
    Serial.println();
}

inline void print(bool v) {
    _ensure_serial();
    Serial.println(v ? "true" : "false");
}

// mesmo formato do std::cout na versao desktop
inline void print(double v) {
    _ensure_serial();
    char buf[32];
    snprintf(buf, sizeof(buf), "%g", v);
    Serial.println(buf);
}
inline void print(float v) { print((double)v); }
inline void print(long double v) { print((double)v); }

inline bool available() {
    _ensure_serial();
    return Serial.available() > 0;
}

inline bool avaible() {
    return available();
}

inline String read() {
    _ensure_serial();
    String s = Serial.readStringUntil('\n');
    s.trim();
    return s;
}

struct ScorpionGPIO {
    uint8_t pinTypes[48] = {0};

    void begin(uint8_t pin, uint8_t mode, uint8_t type = DIGITAL) {
        if (pin < 48) pinTypes[pin] = type;
        pinMode(pin, mode);
    }

    void write(uint8_t pin, int value) {
        if (pin < 48 && pinTypes[pin] == ANALOG) {
            analogWrite(pin, value);
        } else {
            digitalWrite(pin, value);
        }
    }

    int read(uint8_t pin) {
        if (pin < 48 && pinTypes[pin] == ANALOG) {
            return analogRead(pin);
        }
        return digitalRead(pin);
    }
};
ScorpionGPIO gpio;

struct ScorpionTime {
    unsigned long boot() {
        return millis();
    }

    void delay(unsigned long val, uint8_t unit = 0) {
        if (unit == 0) {
            ::delay(val);
        } else if (unit == 1) {
            ::delayMicroseconds(val);
        } else if (unit == 2) {
            ::delay(val * 1000UL);
        }
    }
};
ScorpionTime _scp_time;

struct ScorpionThread {
    TaskHandle_t handles[16] = {nullptr};

    static void _taskWrapper(void* param) {
        void (*fn)() = (void (*)())param;
        if (fn) fn();
        vTaskDelete(nullptr);
    }

    bool create(uint8_t id, void (*fn)()) {
        if (id >= 16 || !fn) return false;
        if (handles[id] != nullptr) {
            vTaskDelete(handles[id]);
            handles[id] = nullptr;
        }
        BaseType_t res = xTaskCreatePinnedToCore(
            _taskWrapper,
            "ScorpionTask",
            4096,
            (void*)fn,
            1,
            &handles[id],
            1
        );
        return res == pdPASS;
    }

    void stop(uint8_t id) {
        if (id < 16 && handles[id] != nullptr) {
            vTaskDelete(handles[id]);
            handles[id] = nullptr;
        }
    }
};
ScorpionThread thread;
"""
CPP_WIFI_RUNTIME = r"""#include <WiFi.h>
#include <WiFiUdp.h>
#include <vector>
#include <algorithm>
#include <cstring>

struct ScorpionWiFi {
    WiFiUDP udp;
    std::vector<uint8_t> buffer;
    IPAddress targetIP;
    uint16_t targetPort = 8888;

    bool exists(const char* ssid) {
        int n = WiFi.scanNetworks();
        for (int i = 0; i < n; ++i) {
            if (WiFi.SSID(i) == ssid) {
                WiFi.scanDelete();
                return true;
            }
        }
        WiFi.scanDelete();
        return false;
    }

    bool connect(const char* ssid, const char* password, size_t bufferSize) {
        buffer.assign(bufferSize, 0);
        WiFi.mode(WIFI_STA);
        WiFi.begin(ssid, password);
        unsigned long start = millis();
        while (WiFi.status() != WL_CONNECTED && millis() - start < 10000) {
            ::delay(100);
        }
        if (WiFi.status() == WL_CONNECTED) {
            targetIP = WiFi.gatewayIP();
            udp.begin(targetPort);
            return true;
        }
        return false;
    }

    bool conect(const char* ssid, const char* password, size_t bufferSize) {
        return connect(ssid, password, bufferSize);
    }

    void disconnect() {
        udp.stop();
        WiFi.disconnect(true);
    }

    bool isConnected() {
        return WiFi.status() == WL_CONNECTED;
    }

    void target(const char* ip, uint16_t port = 8888) {
        targetIP.fromString(ip);
        targetPort = port;
    }

    void clear() {
        std::fill(buffer.begin(), buffer.end(), 0);
    }

    void writeText(size_t offset, const char* text) {
        if (offset >= buffer.size()) return;
        size_t len = strlen(text);
        size_t maxCopy = std::min(len, buffer.size() - offset);
        memcpy(&buffer[offset], text, maxCopy);
    }

    String readText(size_t offset, size_t length) {
        if (offset >= buffer.size()) return "";
        size_t maxRead = std::min(length, buffer.size() - offset);
        String result = "";
        result.reserve(maxRead);
        for (size_t i = 0; i < maxRead; ++i) {
            result += (char)buffer[offset + i];
        }
        return result;
    }

    bool send() {
        if (WiFi.status() != WL_CONNECTED || buffer.empty()) return false;
        udp.beginPacket(targetIP, targetPort);
        udp.write(buffer.data(), buffer.size());
        return udp.endPacket() == 1;
    }

    int receive() {
        int packetSize = udp.parsePacket();
        if (packetSize > 0) {
            clear();
            return udp.read(buffer.data(), buffer.size());
        }
        return 0;
    }

    String ip() {
        return WiFi.localIP().toString();
    }

    int signal() {
        return WiFi.RSSI();
    }
};
ScorpionWiFi wifi;
"""

CPP_BT_RUNTIME = r"""#include <BLEDevice.h>
#include <BLEServer.h>
#include <BLEUtils.h>
#include <BLE2902.h>
#include <vector>
#include <algorithm>
#include <cstring>

struct ScorpionBT : public BLEServerCallbacks, public BLECharacteristicCallbacks {
    BLEServer* pServer = nullptr;
    BLECharacteristic* pTxCharacteristic = nullptr;
    std::vector<uint8_t> buffer;
    std::vector<uint8_t> rxQueue;
    bool deviceConnected = false;

    void onConnect(BLEServer* pServer) override { deviceConnected = true; }
    void onDisconnect(BLEServer* pServer) override {
        deviceConnected = false;
        pServer->getAdvertising()->start();
    }

    void onWrite(BLECharacteristic* pCharacteristic) override {
        String rxValue = pCharacteristic->getValue();
        for (size_t i = 0; i < rxValue.length(); i++) {
            rxQueue.push_back((uint8_t)rxValue[i]);
        }
    }

    bool start(const char* deviceName, size_t bufferSize) {
        buffer.assign(bufferSize, 0);
        rxQueue.clear();
        BLEDevice::init(deviceName);
        pServer = BLEDevice::createServer();
        pServer->setCallbacks(this);

        BLEService* pService = pServer->createService("6E400001-B5A3-F393-E0A9-E50E24DCCA9E");
        pTxCharacteristic = pService->createCharacteristic(
            "6E400003-B5A3-F393-E0A9-E50E24DCCA9E",
            BLECharacteristic::PROPERTY_NOTIFY
        );
        pTxCharacteristic->addDescriptor(new BLE2902());

        BLECharacteristic* pRxCharacteristic = pService->createCharacteristic(
            "6E400002-B5A3-F393-E0A9-E50E24DCCA9E",
            BLECharacteristic::PROPERTY_WRITE
        );
        pRxCharacteristic->setCallbacks(this);

        pService->start();
        pServer->getAdvertising()->start();
        return true;
    }

    bool isConnected() {
        return deviceConnected;
    }

    void clear() {
        std::fill(buffer.begin(), buffer.end(), 0);
    }

    void writeText(size_t offset, const char* text) {
        if (offset >= buffer.size()) return;
        size_t len = strlen(text);
        size_t maxCopy = std::min(len, buffer.size() - offset);
        memcpy(&buffer[offset], text, maxCopy);
    }

    String readText(size_t offset, size_t length) {
        if (offset >= buffer.size()) return "";
        size_t maxRead = std::min(length, buffer.size() - offset);
        String result = "";
        result.reserve(maxRead);
        for (size_t i = 0; i < maxRead; ++i) {
            result += (char)buffer[offset + i];
        }
        return result;
    }

    bool send() {
        if (!deviceConnected || buffer.empty() || !pTxCharacteristic) return false;
        pTxCharacteristic->setValue(buffer.data(), buffer.size());
        pTxCharacteristic->notify();
        return true;
    }

    int receive() {
        if (!rxQueue.empty()) {
            clear();
            size_t toRead = std::min(rxQueue.size(), buffer.size());
            memcpy(buffer.data(), rxQueue.data(), toRead);
            rxQueue.erase(rxQueue.begin(), rxQueue.begin() + toRead);
            return (int)toRead;
        }
        return 0;
    }

    void stop() {
        BLEDevice::deinit(false);
        deviceConnected = false;
    }
};
ScorpionBT bt;
"""


CPP_INT4_BASE = r"""
#include <type_traits>
struct int4_t {
    int8_t val : 4;
    int4_t(int v = 0) : val(v) {}
    operator int8_t() const { return val; }
    int4_t& operator=(int v) { val = v; return *this; }

    int4_t operator+(const int4_t& o) const { return int4_t(val + o.val); }
    int4_t operator-(const int4_t& o) const { return int4_t(val - o.val); }
    int4_t operator*(const int4_t& o) const { return int4_t(val * o.val); }
    int4_t operator/(const int4_t& o) const { return int4_t(o.val != 0 ? val / o.val : 0); }

    bool operator==(const int4_t& o) const { return val == o.val; }
    bool operator!=(const int4_t& o) const { return val != o.val; }
    bool operator<(const int4_t& o) const { return val < o.val; }
    bool operator>(const int4_t& o) const { return val > o.val; }
    bool operator<=(const int4_t& o) const { return val <= o.val; }
    bool operator>=(const int4_t& o) const { return val >= o.val; }

    int4_t operator>>(int shift) const { return int4_t(val >> shift); }
    int4_t operator<<(int shift) const { return int4_t(val << shift); }

    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend auto operator+(const int4_t& a, T b) -> decltype(int() + T()) { return a.val + b; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend auto operator+(T a, const int4_t& b) -> decltype(T() + int()) { return a + b.val; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend auto operator-(const int4_t& a, T b) -> decltype(int() - T()) { return a.val - b; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend auto operator-(T a, const int4_t& b) -> decltype(T() - int()) { return a - b.val; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend auto operator*(const int4_t& a, T b) -> decltype(int() * T()) { return a.val * b; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend auto operator*(T a, const int4_t& b) -> decltype(T() * int()) { return a * b.val; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend auto operator/(const int4_t& a, T b) -> decltype(int() / T()) { return b != 0 ? a.val / b : 0; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend auto operator/(T a, const int4_t& b) -> decltype(T() / int()) { return b.val != 0 ? a / b.val : 0; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend auto operator%(const int4_t& a, T b) -> decltype(int() % T()) { return b != 0 ? a.val % b : 0; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend auto operator%(T a, const int4_t& b) -> decltype(T() % int()) { return b.val != 0 ? a % b.val : 0; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend bool operator==(const int4_t& a, T b) { return a.val == b; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend bool operator==(T a, const int4_t& b) { return a == b.val; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend bool operator!=(const int4_t& a, T b) { return a.val != b; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend bool operator!=(T a, const int4_t& b) { return a != b.val; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend bool operator<(const int4_t& a, T b) { return a.val < b; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend bool operator<(T a, const int4_t& b) { return a < b.val; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend bool operator>(const int4_t& a, T b) { return a.val > b; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend bool operator>(T a, const int4_t& b) { return a > b.val; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend bool operator<=(const int4_t& a, T b) { return a.val <= b; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend bool operator<=(T a, const int4_t& b) { return a <= b.val; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend bool operator>=(const int4_t& a, T b) { return a.val >= b; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend bool operator>=(T a, const int4_t& b) { return a >= b.val; }

    template<class T> int4_t& operator+=(const T& v) { val = (val + v); return *this; }
    template<class T> int4_t& operator-=(const T& v) { val = (val - v); return *this; }
    template<class T> int4_t& operator*=(const T& v) { val = (val * v); return *this; }
    template<class T> int4_t& operator/=(const T& v) { val = (v != 0 ? val / v : 0); return *this; }
    template<class T> int4_t& operator%=(const T& v) { val = (v != 0 ? val % v : 0); return *this; }
    template<class T> int4_t& operator&=(const T& v) { val = (val & v); return *this; }
    template<class T> int4_t& operator|=(const T& v) { val = (val | v); return *this; }
    template<class T> int4_t& operator^=(const T& v) { val = (val ^ v); return *this; }
    template<class T> int4_t& operator<<=(const T& v) { val = (val << v); return *this; }
    template<class T> int4_t& operator>>=(const T& v) { val = (val >> v); return *this; }
    int4_t& operator++() { val = val + 1; return *this; }
    int4_t& operator--() { val = val - 1; return *this; }
    int4_t operator++(int) { int4_t old = *this; ++(*this); return old; }
    int4_t operator--(int) { int4_t old = *this; --(*this); return old; }
};
inline void print(const int4_t& v) { print((int)v.val); }
"""

CPP_UINT4_BASE = r"""
#include <type_traits>
struct uint4_t {
    uint8_t val : 4;
    uint4_t(unsigned int v = 0) : val(v) {}
    operator uint8_t() const { return val; }
    uint4_t& operator=(unsigned int v) { val = v; return *this; }

    uint4_t operator+(const uint4_t& o) const { return uint4_t(val + o.val); }
    uint4_t operator-(const uint4_t& o) const { return uint4_t(val - o.val); }
    uint4_t operator*(const uint4_t& o) const { return uint4_t(val * o.val); }
    uint4_t operator/(const uint4_t& o) const { return uint4_t(o.val != 0 ? val / o.val : 0); }

    bool operator==(const uint4_t& o) const { return val == o.val; }
    bool operator!=(const uint4_t& o) const { return val != o.val; }
    bool operator<(const uint4_t& o) const { return val < o.val; }
    bool operator>(const uint4_t& o) const { return val > o.val; }
    bool operator<=(const uint4_t& o) const { return val <= o.val; }
    bool operator>=(const uint4_t& o) const { return val >= o.val; }

    uint4_t operator>>(int shift) const { return uint4_t(val >> shift); }
    uint4_t operator<<(int shift) const { return uint4_t(val << shift); }

    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend auto operator+(const uint4_t& a, T b) -> decltype(int() + T()) { return a.val + b; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend auto operator+(T a, const uint4_t& b) -> decltype(T() + int()) { return a + b.val; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend auto operator-(const uint4_t& a, T b) -> decltype(int() - T()) { return a.val - b; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend auto operator-(T a, const uint4_t& b) -> decltype(T() - int()) { return a - b.val; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend auto operator*(const uint4_t& a, T b) -> decltype(int() * T()) { return a.val * b; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend auto operator*(T a, const uint4_t& b) -> decltype(T() * int()) { return a * b.val; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend auto operator/(const uint4_t& a, T b) -> decltype(int() / T()) { return b != 0 ? a.val / b : 0; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend auto operator/(T a, const uint4_t& b) -> decltype(T() / int()) { return b.val != 0 ? a / b.val : 0; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend auto operator%(const uint4_t& a, T b) -> decltype(int() % T()) { return b != 0 ? a.val % b : 0; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend auto operator%(T a, const uint4_t& b) -> decltype(T() % int()) { return b.val != 0 ? a % b.val : 0; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend bool operator==(const uint4_t& a, T b) { return a.val == b; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend bool operator==(T a, const uint4_t& b) { return a == b.val; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend bool operator!=(const uint4_t& a, T b) { return a.val != b; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend bool operator!=(T a, const uint4_t& b) { return a != b.val; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend bool operator<(const uint4_t& a, T b) { return a.val < b; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend bool operator<(T a, const uint4_t& b) { return a < b.val; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend bool operator>(const uint4_t& a, T b) { return a.val > b; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend bool operator>(T a, const uint4_t& b) { return a > b.val; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend bool operator<=(const uint4_t& a, T b) { return a.val <= b; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend bool operator<=(T a, const uint4_t& b) { return a <= b.val; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend bool operator>=(const uint4_t& a, T b) { return a.val >= b; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend bool operator>=(T a, const uint4_t& b) { return a >= b.val; }

    template<class T> uint4_t& operator+=(const T& v) { val = (val + v); return *this; }
    template<class T> uint4_t& operator-=(const T& v) { val = (val - v); return *this; }
    template<class T> uint4_t& operator*=(const T& v) { val = (val * v); return *this; }
    template<class T> uint4_t& operator/=(const T& v) { val = (v != 0 ? val / v : 0); return *this; }
    template<class T> uint4_t& operator%=(const T& v) { val = (v != 0 ? val % v : 0); return *this; }
    template<class T> uint4_t& operator&=(const T& v) { val = (val & v); return *this; }
    template<class T> uint4_t& operator|=(const T& v) { val = (val | v); return *this; }
    template<class T> uint4_t& operator^=(const T& v) { val = (val ^ v); return *this; }
    template<class T> uint4_t& operator<<=(const T& v) { val = (val << v); return *this; }
    template<class T> uint4_t& operator>>=(const T& v) { val = (val >> v); return *this; }
    uint4_t& operator++() { val = val + 1; return *this; }
    uint4_t& operator--() { val = val - 1; return *this; }
    uint4_t operator++(int) { uint4_t old = *this; ++(*this); return old; }
    uint4_t operator--(int) { uint4_t old = *this; --(*this); return old; }
};
inline void print(const uint4_t& v) { print((int)v.val); }
"""

CPP_DECIMAL_BASE = r"""
#include <type_traits>
struct decimal;
struct doubleDecimal;

inline void _pack_decimal(decimal& d, double v);
inline double _unpack_decimal(const decimal& d);
inline void _pack_doubleDecimal(doubleDecimal& d, long double v);
inline long double _unpack_doubleDecimal(const doubleDecimal& d);

struct decimal {
    uint32_t s : 1;
    uint32_t e : 8;
    uint32_t m : 23;
    static constexpr int16_t b = 127;

    decimal(double v = 0.0) { _pack_decimal(*this, v); }
    operator double() const { return _unpack_decimal(*this); }
    decimal& operator=(double v) { _pack_decimal(*this, v); return *this; }

    decimal operator+(const decimal& o) const { return decimal((double)(*this) + (double)o); }
    decimal operator-(const decimal& o) const { return decimal((double)(*this) - (double)o); }
    decimal operator*(const decimal& o) const { return decimal((double)(*this) * (double)o); }
    decimal operator/(const decimal& o) const { return decimal((double)(*this) / (double)o); }

    bool operator==(const decimal& o) const { return (double)(*this) == (double)o; }
    bool operator!=(const decimal& o) const { return (double)(*this) != (double)o; }
    bool operator<(const decimal& o) const { return (double)(*this) < (double)o; }
    bool operator>(const decimal& o) const { return (double)(*this) > (double)o; }
    bool operator<=(const decimal& o) const { return (double)(*this) <= (double)o; }
    bool operator>=(const decimal& o) const { return (double)(*this) >= (double)o; }

    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend decimal operator+(const decimal& a, T b) { return decimal((double)a + (double)b); }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend decimal operator+(T a, const decimal& b) { return decimal((double)a + (double)b); }
    template<class T> decimal& operator+=(const T& v) { return *this = (double)(*this) + (double)v; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend decimal operator-(const decimal& a, T b) { return decimal((double)a - (double)b); }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend decimal operator-(T a, const decimal& b) { return decimal((double)a - (double)b); }
    template<class T> decimal& operator-=(const T& v) { return *this = (double)(*this) - (double)v; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend decimal operator*(const decimal& a, T b) { return decimal((double)a * (double)b); }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend decimal operator*(T a, const decimal& b) { return decimal((double)a * (double)b); }
    template<class T> decimal& operator*=(const T& v) { return *this = (double)(*this) * (double)v; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend decimal operator/(const decimal& a, T b) { return decimal((double)a / (double)b); }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend decimal operator/(T a, const decimal& b) { return decimal((double)a / (double)b); }
    template<class T> decimal& operator/=(const T& v) { return *this = (double)(*this) / (double)v; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend bool operator==(const decimal& a, T b) { return (double)a == (double)b; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend bool operator==(T a, const decimal& b) { return (double)a == (double)b; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend bool operator!=(const decimal& a, T b) { return (double)a != (double)b; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend bool operator!=(T a, const decimal& b) { return (double)a != (double)b; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend bool operator<(const decimal& a, T b) { return (double)a < (double)b; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend bool operator<(T a, const decimal& b) { return (double)a < (double)b; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend bool operator>(const decimal& a, T b) { return (double)a > (double)b; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend bool operator>(T a, const decimal& b) { return (double)a > (double)b; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend bool operator<=(const decimal& a, T b) { return (double)a <= (double)b; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend bool operator<=(T a, const decimal& b) { return (double)a <= (double)b; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend bool operator>=(const decimal& a, T b) { return (double)a >= (double)b; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend bool operator>=(T a, const decimal& b) { return (double)a >= (double)b; }
    decimal& operator++() { return *this += 1; }
    decimal& operator--() { return *this -= 1; }
    decimal operator++(int) { decimal old = *this; ++(*this); return old; }
    decimal operator--(int) { decimal old = *this; --(*this); return old; }
};

struct doubleDecimal {
    uint64_t s : 1;
    uint64_t e : 10;
    uint64_t m : 53;
    static constexpr int16_t b = 512;

    doubleDecimal(long double v = 0.0L) { _pack_doubleDecimal(*this, v); }
    operator long double() const { return _unpack_doubleDecimal(*this); }
    doubleDecimal& operator=(long double v) { _pack_doubleDecimal(*this, v); return *this; }

    doubleDecimal operator+(const doubleDecimal& o) const { return doubleDecimal((long double)(*this) + (long double)o); }
    doubleDecimal operator-(const doubleDecimal& o) const { return doubleDecimal((long double)(*this) - (long double)o); }
    doubleDecimal operator*(const doubleDecimal& o) const { return doubleDecimal((long double)(*this) * (long double)o); }
    doubleDecimal operator/(const doubleDecimal& o) const { return doubleDecimal((long double)(*this) / (long double)o); }

    bool operator==(const doubleDecimal& o) const { return (long double)(*this) == (long double)o; }
    bool operator!=(const doubleDecimal& o) const { return (long double)(*this) != (long double)o; }
    bool operator<(const doubleDecimal& o) const { return (long double)(*this) < (long double)o; }
    bool operator>(const doubleDecimal& o) const { return (long double)(*this) > (long double)o; }
    bool operator<=(const doubleDecimal& o) const { return (long double)(*this) <= (long double)o; }
    bool operator>=(const doubleDecimal& o) const { return (long double)(*this) >= (long double)o; }

    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend doubleDecimal operator+(const doubleDecimal& a, T b) { return doubleDecimal((long double)a + (long double)b); }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend doubleDecimal operator+(T a, const doubleDecimal& b) { return doubleDecimal((long double)a + (long double)b); }
    template<class T> doubleDecimal& operator+=(const T& v) { return *this = (long double)(*this) + (long double)v; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend doubleDecimal operator-(const doubleDecimal& a, T b) { return doubleDecimal((long double)a - (long double)b); }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend doubleDecimal operator-(T a, const doubleDecimal& b) { return doubleDecimal((long double)a - (long double)b); }
    template<class T> doubleDecimal& operator-=(const T& v) { return *this = (long double)(*this) - (long double)v; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend doubleDecimal operator*(const doubleDecimal& a, T b) { return doubleDecimal((long double)a * (long double)b); }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend doubleDecimal operator*(T a, const doubleDecimal& b) { return doubleDecimal((long double)a * (long double)b); }
    template<class T> doubleDecimal& operator*=(const T& v) { return *this = (long double)(*this) * (long double)v; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend doubleDecimal operator/(const doubleDecimal& a, T b) { return doubleDecimal((long double)a / (long double)b); }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend doubleDecimal operator/(T a, const doubleDecimal& b) { return doubleDecimal((long double)a / (long double)b); }
    template<class T> doubleDecimal& operator/=(const T& v) { return *this = (long double)(*this) / (long double)v; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend bool operator==(const doubleDecimal& a, T b) { return (long double)a == (long double)b; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend bool operator==(T a, const doubleDecimal& b) { return (long double)a == (long double)b; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend bool operator!=(const doubleDecimal& a, T b) { return (long double)a != (long double)b; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend bool operator!=(T a, const doubleDecimal& b) { return (long double)a != (long double)b; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend bool operator<(const doubleDecimal& a, T b) { return (long double)a < (long double)b; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend bool operator<(T a, const doubleDecimal& b) { return (long double)a < (long double)b; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend bool operator>(const doubleDecimal& a, T b) { return (long double)a > (long double)b; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend bool operator>(T a, const doubleDecimal& b) { return (long double)a > (long double)b; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend bool operator<=(const doubleDecimal& a, T b) { return (long double)a <= (long double)b; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend bool operator<=(T a, const doubleDecimal& b) { return (long double)a <= (long double)b; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend bool operator>=(const doubleDecimal& a, T b) { return (long double)a >= (long double)b; }
    template<class T, class = typename std::enable_if<std::is_arithmetic<T>::value>::type>
    friend bool operator>=(T a, const doubleDecimal& b) { return (long double)a >= (long double)b; }
    doubleDecimal& operator++() { return *this += 1; }
    doubleDecimal& operator--() { return *this -= 1; }
    doubleDecimal operator++(int) { doubleDecimal old = *this; ++(*this); return old; }
    doubleDecimal operator--(int) { doubleDecimal old = *this; --(*this); return old; }
};

inline void _pack_decimal(decimal& d, double v) {
    if (v == 0.0) { d.s = 0; d.e = decimal::b; d.m = 0; return; }
    d.s = (v < 0.0) ? 1 : 0;
    double abs_v = fabs(v);
    int exp10 = (int)floor(log10(abs_v)) - 6;
    if (exp10 + decimal::b < 0) exp10 = -decimal::b;
    if (exp10 + decimal::b > 255) exp10 = 255 - decimal::b;
    double scaled = round(abs_v / pow(10.0, exp10));
    while (scaled > 8388607.0 && (exp10 + decimal::b) < 255) {
        scaled = round(scaled / 10.0);
        exp10++;
    }
    d.e = (uint32_t)(exp10 + decimal::b);
    d.m = (uint32_t)scaled;
}

inline double _unpack_decimal(const decimal& d) {
    if (d.m == 0) return 0.0;
    double val = (double)d.m * pow(10.0, (int)d.e - decimal::b);
    return d.s ? -val : val;
}

inline void _pack_doubleDecimal(doubleDecimal& d, long double v) {
    if (v == 0.0L) { d.s = 0; d.e = doubleDecimal::b; d.m = 0; return; }
    d.s = (v < 0.0L) ? 1 : 0;
    long double abs_v = fabsl(v);
    int exp10 = (int)floorl(log10l(abs_v)) - 14;
    if (exp10 + doubleDecimal::b < 0) exp10 = -doubleDecimal::b;
    if (exp10 + doubleDecimal::b > 1023) exp10 = 1023 - doubleDecimal::b;
    long double scaled = roundl(abs_v / powl(10.0L, exp10));
    while (scaled > 9007199254740991.0L && (exp10 + doubleDecimal::b) < 1023) {
        scaled = roundl(scaled / 10.0L);
        exp10++;
    }
    d.e = (uint64_t)(exp10 + doubleDecimal::b);
    d.m = (uint64_t)scaled;
}

inline long double _unpack_doubleDecimal(const doubleDecimal& d) {
    if (d.m == 0) return 0.0L;
    long double val = (long double)d.m * powl(10.0L, (int)d.e - doubleDecimal::b);
    return d.s ? -val : val;
}
inline void print(const decimal& v) { print((double)v); }
inline void print(const doubleDecimal& v) { print((double)(long double)v); }
"""


CPP_ALL_BASE = r"""
#include <string>
inline std::string _scp_float_to_string(double value, int precision) {
    char buf[64];
    snprintf(buf, sizeof(buf), "%.*f", precision, value);
    return std::string(buf);
}
struct MLAll {
    enum Type { NONE, INT, FLOAT, BOOL, CHAR, STR } type = NONE;
    int64_t i_val = 0;
    long double f_val = 0.0L;
    bool b_val = false;
    char c_val = '\0';
    std::string s_val = "";

    MLAll() : type(NONE) {}

    // --- Inicializacao segura via create(valor, "tipo") ---
    void create(int64_t val, const char* typeName) {
        std::string t = std::string(typeName);
        if (t == "int4" || t == "uint4" || t == "int8" || t == "uint8" ||
            t == "int16" || t == "uint16" || t == "int32" || t == "uint32" ||
            t == "int64" || t == "uint64") {
            type = INT;
            i_val = val;
        } else if (t == "float" || t == "double" || t == "quad" ||
                   t == "decimal" || t == "doubleDecimal") {
            type = FLOAT;
            f_val = (long double)val;
        } else if (t == "bool") {
            type = BOOL;
            b_val = (val != 0);
        }
    }

    void create(int val, const char* typeName) { create((int64_t)val, typeName); }
    void create(uint64_t val, const char* typeName) { create((int64_t)val, typeName); }
    void create(uint32_t val, const char* typeName) { create((int64_t)val, typeName); }

    void create(long double val, const char* typeName) {
        std::string t = std::string(typeName);
        if (t == "float" || t == "double" || t == "quad" ||
            t == "decimal" || t == "doubleDecimal") {
            type = FLOAT;
            f_val = val;
        } else if (t == "int4" || t == "uint4" || t == "int8" || t == "uint8" ||
                   t == "int16" || t == "uint16" || t == "int32" || t == "uint32" ||
                   t == "int64" || t == "uint64") {
            type = INT;
            i_val = (int64_t)val;
        }
    }

    void create(double val, const char* typeName) { create((long double)val, typeName); }
    void create(float val, const char* typeName) { create((long double)val, typeName); }

    void create(bool val, const char* typeName) {
        if (std::string(typeName) == "bool") {
            type = BOOL;
            b_val = val;
        }
    }

    void create(char val, const char* typeName) {
        if (std::string(typeName) == "char") {
            type = CHAR;
            c_val = val;
        }
    }

    void create(const char* val, const char* typeName) {
        std::string t = std::string(typeName);
        if (t == "std::string") {
            type = STR;
            s_val = std::string(val);
        } else if (t == "char") {
            type = CHAR;
            c_val = val[0];
        }
    }

    void create(std::string val, const char* typeName) {
        create(val.c_str(), typeName);
    }

    MLAll& operator++() { if (type == INT) i_val++; else if (type == FLOAT) f_val += 1; return *this; }
    MLAll& operator--() { if (type == INT) i_val--; else if (type == FLOAT) f_val -= 1; return *this; }
    MLAll operator++(int) { MLAll old = *this; ++(*this); return old; }
    MLAll operator--(int) { MLAll old = *this; --(*this); return old; }

    // =========================================================
    // 1. OPERACOES ENTRE DOIS 'all' (MLAll op MLAll)
    // =========================================================
    MLAll operator+(const MLAll& o) const {
        if (type != o.type) return MLAll();
        MLAll res;
        if (type == INT) { res.create(i_val + o.i_val, "int64"); }
        else if (type == FLOAT) { res.create(f_val + o.f_val, "double"); }
        else if (type == STR) { res.create(s_val + o.s_val, "std::string"); }
        return res;
    }

    MLAll operator-(const MLAll& o) const {
        if (type != o.type) return MLAll();
        MLAll res;
        if (type == INT) { res.create(i_val - o.i_val, "int64"); }
        else if (type == FLOAT) { res.create(f_val - o.f_val, "double"); }
        return res;
    }

    MLAll operator*(const MLAll& o) const {
        if (type != o.type) return MLAll();
        MLAll res;
        if (type == INT) { res.create(i_val * o.i_val, "int64"); }
        else if (type == FLOAT) { res.create(f_val * o.f_val, "double"); }
        return res;
    }

    MLAll operator/(const MLAll& o) const {
        if (type != o.type) return MLAll();
        MLAll res;
        if (type == INT && o.i_val != 0) { res.create(i_val / o.i_val, "int64"); }
        else if (type == FLOAT && o.f_val != 0.0L) { res.create(f_val / o.f_val, "double"); }
        return res;
    }

    bool operator==(const MLAll& o) const {
        if (type != o.type) return false;
        if (type == INT) return i_val == o.i_val;
        if (type == FLOAT) return f_val == o.f_val;
        if (type == BOOL) return b_val == o.b_val;
        if (type == CHAR) return c_val == o.c_val;
        if (type == STR) return s_val == o.s_val;
        return true;
    }

    bool operator!=(const MLAll& o) const { return !(*this == o); }

    bool operator<(const MLAll& o) const {
        if (type != o.type) return false;
        if (type == INT) return i_val < o.i_val;
        if (type == FLOAT) return f_val < o.f_val;
        if (type == CHAR) return c_val < o.c_val;
        if (type == STR) return s_val < o.s_val;
        return false;
    }

    bool operator>(const MLAll& o) const {
        if (type != o.type) return false;
        if (type == INT) return i_val > o.i_val;
        if (type == FLOAT) return f_val > o.f_val;
        if (type == CHAR) return c_val > o.c_val;
        if (type == STR) return s_val > o.s_val;
        return false;
    }

    bool operator<=(const MLAll& o) const { return (*this < o) || (*this == o); }
    bool operator>=(const MLAll& o) const { return (*this > o) || (*this == o); }

    // =========================================================
    // 2. INTEIROS NATIVOS (int, int8..64, uint8..64)
    // =========================================================
    MLAll operator+(int64_t v) const { if (type != INT) return MLAll(); MLAll r; r.create(i_val + v, "int64"); return r; }
    MLAll operator-(int64_t v) const { if (type != INT) return MLAll(); MLAll r; r.create(i_val - v, "int64"); return r; }
    MLAll operator*(int64_t v) const { if (type != INT) return MLAll(); MLAll r; r.create(i_val * v, "int64"); return r; }
    MLAll operator/(int64_t v) const { if (type != INT || v == 0) return MLAll(); MLAll r; r.create(i_val / v, "int64"); return r; }

    bool operator==(int64_t v) const { return type == INT && i_val == v; }
    bool operator!=(int64_t v) const { return !(*this == v); }
    bool operator<(int64_t v) const { return type == INT && i_val < v; }
    bool operator>(int64_t v) const { return type == INT && i_val > v; }
    bool operator<=(int64_t v) const { return type == INT && i_val <= v; }
    bool operator>=(int64_t v) const { return type == INT && i_val >= v; }

    MLAll operator+(int v) const { return *this + (int64_t)v; }
    MLAll operator-(int v) const { return *this - (int64_t)v; }
    MLAll operator*(int v) const { return *this * (int64_t)v; }
    MLAll operator/(int v) const { return *this / (int64_t)v; }
    bool operator==(int v) const { return *this == (int64_t)v; }
    bool operator!=(int v) const { return *this != (int64_t)v; }
    bool operator<(int v) const { return *this < (int64_t)v; }
    bool operator>(int v) const { return *this > (int64_t)v; }
    bool operator<=(int v) const { return *this <= (int64_t)v; }
    bool operator>=(int v) const { return *this >= (int64_t)v; }

    friend MLAll operator+(int32_t lhs, const MLAll& rhs) { return rhs + lhs; }
    friend MLAll operator-(int32_t lhs, const MLAll& rhs) { if (rhs.type != INT) return MLAll(); MLAll r; r.create((int64_t)lhs - rhs.i_val, "int64"); return r; }
    friend MLAll operator*(int32_t lhs, const MLAll& rhs) { return rhs * lhs; }
    friend MLAll operator/(int32_t lhs, const MLAll& rhs) { if (rhs.type != INT || rhs.i_val == 0) return MLAll(); MLAll r; r.create((int64_t)lhs / rhs.i_val, "int64"); return r; }
    friend bool operator==(int32_t lhs, const MLAll& rhs) { return rhs == lhs; }
    friend bool operator!=(int32_t lhs, const MLAll& rhs) { return rhs != lhs; }
    friend bool operator<(int32_t lhs, const MLAll& rhs) { return rhs > lhs; }
    friend bool operator>(int32_t lhs, const MLAll& rhs) { return rhs < lhs; }
    friend bool operator<=(int32_t lhs, const MLAll& rhs) { return rhs >= lhs; }
    friend bool operator>=(int32_t lhs, const MLAll& rhs) { return rhs <= lhs; }
    // =========================================================
    // 3. FLOATS / DOUBLES / DECIMALS NATIVOS
    // =========================================================
    MLAll operator+(double v) const { if (type != FLOAT) return MLAll(); MLAll r; r.create(f_val + (long double)v, "double"); return r; }
    MLAll operator-(double v) const { if (type != FLOAT) return MLAll(); MLAll r; r.create(f_val - (long double)v, "double"); return r; }
    MLAll operator*(double v) const { if (type != FLOAT) return MLAll(); MLAll r; r.create(f_val * (long double)v, "double"); return r; }
    MLAll operator/(double v) const { if (type != FLOAT || v == 0.0) return MLAll(); MLAll r; r.create(f_val / (long double)v, "double"); return r; }

    bool operator==(double v) const { return type == FLOAT && f_val == (long double)v; }
    bool operator!=(double v) const { return !(*this == v); }
    bool operator<(double v) const { return type == FLOAT && f_val < (long double)v; }
    bool operator>(double v) const { return type == FLOAT && f_val > (long double)v; }
    bool operator<=(double v) const { return type == FLOAT && f_val <= (long double)v; }
    bool operator>=(double v) const { return type == FLOAT && f_val >= (long double)v; }

    friend MLAll operator+(double lhs, const MLAll& rhs) { return rhs + lhs; }
    friend MLAll operator-(double lhs, const MLAll& rhs) { if (rhs.type != FLOAT) return MLAll(); MLAll r; r.create((long double)lhs - rhs.f_val, "double"); return r; }
    friend MLAll operator*(double lhs, const MLAll& rhs) { return rhs * lhs; }
    friend MLAll operator/(double lhs, const MLAll& rhs) { if (rhs.type != FLOAT || rhs.f_val == 0.0L) return MLAll(); MLAll r; r.create((long double)lhs / rhs.f_val, "double"); return r; }
    friend bool operator==(double lhs, const MLAll& rhs) { return rhs == lhs; }
    friend bool operator!=(double lhs, const MLAll& rhs) { return rhs != lhs; }
    friend bool operator<(double lhs, const MLAll& rhs) { return rhs > lhs; }
    friend bool operator>(double lhs, const MLAll& rhs) { return rhs < lhs; }
    friend bool operator<=(double lhs, const MLAll& rhs) { return rhs >= lhs; }
    friend bool operator>=(double lhs, const MLAll& rhs) { return rhs <= lhs; }

    // =========================================================
    // 4. STRINGS NATIVAS ("texto" e std::string)
    // =========================================================
    MLAll operator+(const char* v) const { if (type != STR) return MLAll(); MLAll r; r.create(s_val + std::string(v), "std::string"); return r; }
    MLAll operator+(const std::string& v) const { if (type != STR) return MLAll(); MLAll r; r.create(s_val + v, "std::string"); return r; }

    bool operator==(const char* v) const { return type == STR && s_val == std::string(v); }
    bool operator!=(const char* v) const { return !(*this == v); }
    bool operator<(const char* v) const { return type == STR && s_val < std::string(v); }
    bool operator>(const char* v) const { return type == STR && s_val > std::string(v); }
    bool operator<=(const char* v) const { return type == STR && s_val <= std::string(v); }
    bool operator>=(const char* v) const { return type == STR && s_val >= std::string(v); }

    bool operator==(const std::string& v) const { return type == STR && s_val == v; }
    bool operator!=(const std::string& v) const { return !(*this == v); }
    bool operator<(const std::string& v) const { return type == STR && s_val < v; }
    bool operator>(const std::string& v) const { return type == STR && s_val > v; }
    bool operator<=(const std::string& v) const { return type == STR && s_val <= v; }
    bool operator>=(const std::string& v) const { return type == STR && s_val >= v; }

    friend MLAll operator+(const char* lhs, const MLAll& rhs) { if (rhs.type != STR) return MLAll(); MLAll r; r.create(std::string(lhs) + rhs.s_val, "std::string"); return r; }
    friend bool operator==(const char* lhs, const MLAll& rhs) { return rhs == lhs; }
    friend bool operator!=(const char* lhs, const MLAll& rhs) { return rhs != lhs; }

    // =========================================================
    // 5. CHAR E BOOL NATIVOS
    // =========================================================
    bool operator==(char v) const { return type == CHAR && c_val == v; }
    bool operator!=(char v) const { return !(*this == v); }
    bool operator<(char v) const { return type == CHAR && c_val < v; }
    bool operator>(char v) const { return type == CHAR && c_val > v; }
    bool operator<=(char v) const { return type == CHAR && c_val <= v; }
    bool operator>=(char v) const { return type == CHAR && c_val >= v; }

    bool operator==(bool v) const { return type == BOOL && b_val == v; }
    bool operator!=(bool v) const { return !(*this == v); }

    // =========================================================
    // 6. CONVERSAO PARA IMPRESSAO (print)
    // =========================================================
    operator std::string() const {
        if (type == STR) return s_val;
        if (type == INT) return std::to_string(i_val);
        if (type == FLOAT) return _scp_float_to_string((double)f_val, 4);
        if (type == BOOL) return b_val ? "true" : "false";
        if (type == CHAR) return std::string(1, c_val);
        return "";
    }
};

inline void print(const MLAll& val) {
    _ensure_serial();
    Serial.println(static_cast<std::string>(val).c_str());
}
inline MLAll _scp_all(const MLAll& v) { return v; }
inline MLAll _scp_all(int v) { MLAll r; r.create((int64_t)v, "int64"); return r; }
inline MLAll _scp_all(long v) { MLAll r; r.create((int64_t)v, "int64"); return r; }
inline MLAll _scp_all(long long v) { MLAll r; r.create((int64_t)v, "int64"); return r; }
inline MLAll _scp_all(unsigned int v) { MLAll r; r.create((int64_t)v, "uint64"); return r; }
inline MLAll _scp_all(unsigned long v) { MLAll r; r.create((int64_t)v, "uint64"); return r; }
inline MLAll _scp_all(unsigned long long v) { MLAll r; r.create((int64_t)v, "uint64"); return r; }
inline MLAll _scp_all(float v) { MLAll r; r.create((long double)v, "double"); return r; }
inline MLAll _scp_all(double v) { MLAll r; r.create((long double)v, "double"); return r; }
inline MLAll _scp_all(long double v) { MLAll r; r.create((long double)v, "double"); return r; }
inline MLAll _scp_all(bool v) { MLAll r; r.create((bool)v, "bool"); return r; }
inline MLAll _scp_all(char v) { MLAll r; r.create((char)v, "char"); return r; }
inline MLAll _scp_all(const char* v) { MLAll r; r.create(v, "std::string"); return r; }
inline MLAll _scp_all(const std::string& v) { return _scp_all(v.c_str()); }
inline MLAll _scp_all(const String& v) { return _scp_all(v.c_str()); }

"""

types = []
put_structs = []
structs = {"int4": CPP_INT4_BASE, "uint4": CPP_UINT4_BASE, "decimal": CPP_DECIMAL_BASE, "doubleDecimal": CPP_DECIMAL_BASE, "all": CPP_ALL_BASE}
types_structs = ["int4", "uint4", "decimal", "doubleDecimal", "all"]

TYPE_MAP = {
    "int4": "int4_t",
    "uint4": "uint4_t",
    "int8": "int8_t",
    "uint8": "uint8_t",
    "int16": "int16_t",
    "uint16": "uint16_t",
    "int32": "int32_t",
    "uint32": "uint32_t",
    "int64": "int64_t",
    "uint64": "uint64_t",
    "float": "float",
    "double": "double",
    "quad": "long double",
    "decimal": "decimal",
    "doubleDecimal": "doubleDecimal",
    "bool": "bool",
    "String": "String",
    "char": "char",
    "void": "void",
    "all": "MLAll"
}

class CPPTranslator:
    def __init__(self):
        self.global_vars = []
        self.context_stack = []

    def map_type(self, scp_type: str) -> str:
        if scp_type in types_structs:
            if scp_type not in types:
                types.append(scp_type)
                if structs[scp_type] not in put_structs:
                    put_structs.append(structs[scp_type])
        return TYPE_MAP.get(scp_type, scp_type)

    def collect_types(self, ast: dict):
        self.func_params, self.func_returns, self.members, self.globals = {}, {}, {}, {}
        env = ast["environment"]
        methods = []
        for c in env["classes"]:
            for attr in c["class"]["attributes"]:
                self.declare(attr, self.members)
            methods += c["class"]["methods"]
        for fn in env["functions"] + methods:
            f = fn["function"]
            self.func_params[f["name"]] = [p["type"] for p in f["params"]]
            self.func_returns[f["name"]] = f["return_type"]
        for stmt in ast["head"]:
            self.declare(stmt, self.globals)
        self.scope = dict(self.globals)

    def declare(self, stmt: dict, scope: dict):
        if "var_decl" in stmt:
            vd = stmt["var_decl"]
            scope[vd["name"]] = "list:" + vd["element_type"] if vd["type"] == "list" else vd["type"]

    def type_of(self, expr: dict):
        if "identifier" in expr:
            return self.scope.get(expr["identifier"])
        if "index_access" in expr:
            t = self.type_of(expr["index_access"]["target"]) or ""
            return t[5:] if t.startswith("list:") else None
        if "member_access" in expr:
            return self.members.get(expr["member_access"]["member"])
        if "func_call" in expr:
            return self.func_returns.get(expr["func_call"]["name"])
        return None

    def gen_value(self, expr: dict, target_type: str = None) -> str:
        code = self.gen_expr(expr, expected_type=target_type)
        return f"_scp_all({code})" if target_type == "all" else code

    def get_error_return(self, func_type: str) -> str:
        if func_type == "void":
            return "return;"
        if func_type == "String":
            return 'return "E";'
        if func_type == "char":
            return "return 'E';"
        if func_type == "bool":
            return "return false;"
        if func_type == "list":
            return "return {};"
        return "return -1;"

    def translate(self, ast: dict) -> str:
        self.global_vars = []
        self.context_stack = []
        self.collect_types(ast)

        body_sections = []

        for d in ast["environment"]["defines"]:
            name = d["define"]["name"]
            val = d["define"]["value"]
            body_sections.append(f"#define {name} {val}")

        if ast["environment"]["defines"]:
            body_sections.append("")
            
        for nat in ast["environment"].get("native", []):
            body_sections.append(self.gen_stmt(nat, 0))

        if ast["environment"].get("native"):
            body_sections.append("")

        classes_code = [self.gen_class(c) for c in ast["environment"]["classes"]]
        funcs_code = [self.gen_function(f) for f in ast["environment"]["functions"]]

        head_code = self.gen_head(ast["head"])
        body_code = self.gen_body(ast["body"])

        body_sections.extend(classes_code)

        if self.global_vars:
            body_sections.extend(self.global_vars)
            body_sections.append("")

        body_sections.extend(funcs_code)
        body_sections.append(head_code)
        body_sections.append(body_code)

        user_code = "\n".join(body_sections)

        headers = [CPP_RUNTIME_BASE]
        if "wifi." in user_code:
            headers.append(CPP_WIFI_RUNTIME)
        if "bt." in user_code:
            headers.append(CPP_BT_RUNTIME)

        all_structs_code = "\n".join(put_structs)
        return "\n".join(headers) + "\n" + all_structs_code + "\n" + user_code
    
    def gen_class(self, cls_node: dict) -> str:
        c = cls_node["class"]
        lines = [f"class {c['name']} {{", "public:"]
        for attr in c["attributes"]:
            lines.append(self.gen_stmt(attr, 1))
        for method in c["methods"]:
            method_lines = self.gen_function(method).splitlines()
            for ml in method_lines:
                lines.append(f"    {ml}" if ml else "")
        lines.append("};\n")
        return "\n".join(lines)

    def gen_function(self, fn_node: dict) -> str:
        f = fn_node["function"]
        if f["return_type"] == "list":
            elem_type = self.map_type(f["return_list_element_type"])
            ret_type = f"std::array<{elem_type}, {f['return_list_size']}>"
        else:
            ret_type = self.map_type(f["return_type"])
        params_str = ", ".join(f"{self.map_type(p['type'])} {p['name']}" for p in f["params"])

        self.context_stack.append(f"func:{f['return_type']}")
        lines = [f"{ret_type} {f['name']}({params_str}) {{"]
        self.scope = {**self.globals, **self.members, **{p["name"]: p["type"] for p in f["params"]}}

        for stmt in f["body"]:
            lines.append(self.gen_stmt(stmt, 1))

        if f["end_return"] is not None:
            ret_expr = self.gen_value(f["end_return"], f["return_type"])
            lines.append(f"    return {ret_expr};")

        lines.append("}\n")
        self.context_stack.pop()
        return "\n".join(lines)

    def gen_head(self, statements: list) -> str:
        self.context_stack.append("head")
        lines = ["void setup() {"]

        self.scope = dict(self.globals)
        for stmt in statements:
            if "var_decl" in stmt:
                vd = stmt["var_decl"]
                if vd["type"] == "list":
                    elem_cpp = self.map_type(vd["element_type"])
                    self.global_vars.append(f"std::array<{elem_cpp}, {vd['size']}> {vd['name']};")
                    if vd.get("value") is not None:
                        val_code = self.gen_expr(vd["value"])
                        lines.append(f"    // init {vd['name']} = {val_code}")
                else:
                    cpp_type = self.map_type(vd["type"])
                    self.global_vars.append(f"{cpp_type} {vd['name']};")
                    if vd.get("value") is not None:
                        val_code = self.gen_value(vd["value"], vd["type"])
                        lines.append(f"    {vd['name']} = {val_code};")
            else:
                lines.append(self.gen_stmt(stmt, 1))

        lines.append("}\n")
        self.context_stack.pop()
        return "\n".join(lines)

    def gen_body(self, statements: list) -> str:
        self.context_stack.append("body")
        lines = ["void loop() {"]

        self.scope = dict(self.globals)
        for stmt in statements:
            lines.append(self.gen_stmt(stmt, 1))

        lines.append("}\n")
        self.context_stack.pop()
        return "\n".join(lines)

    def gen_stmt(self, stmt: dict, indent: int) -> str:
        pad = "    " * indent

        if "var_decl" in stmt:
            vd = stmt["var_decl"]
            self.declare(stmt, self.scope)
            if vd["type"] == "list":
                elem_cpp = self.map_type(vd["element_type"])
                val_part = f" = {self.gen_expr(vd['value'])}" if vd.get("value") is not None else ""
                return f"{pad}std::array<{elem_cpp}, {vd['size']}> {vd['name']}{val_part};"
            else:
                cpp_type = self.map_type(vd["type"])
                val_part = f" = {self.gen_value(vd['value'], vd['type'])}" if vd.get("value") is not None else ""
                return f"{pad}{cpp_type} {vd['name']}{val_part};"

        elif "var_attribution" in stmt:
            attr = stmt["var_attribution"]
            target_code = self.gen_expr(attr["target"])
            op = attr.get("op", "=")
            ttype = self.type_of(attr["target"])
            if ttype == "all":
                val_code = self.gen_expr(attr["value"])
                if op != "=":
                    val_code, op = f"{target_code} {op[:-1]} ({val_code})", "="
                val_code = f"_scp_all({val_code})"
            else:
                val_code = self.gen_expr(attr["value"], expected_type=ttype)
            return f"{pad}{target_code} {op} {val_code};"

        elif "if" in stmt:
            if_node = stmt["if"]
            cond = self.gen_expr(if_node["condition"])
            lines = [f"{pad}if ({cond}) {{"]
            for s in if_node["body"]:
                lines.append(self.gen_stmt(s, indent + 1))

            for elif_node in stmt.get("elif", []):
                e_cond = self.gen_expr(elif_node["condition"])
                lines.append(f"{pad}}} else if ({e_cond}) {{")
                for s in elif_node["body"]:
                    lines.append(self.gen_stmt(s, indent + 1))

            if "else" in stmt:
                lines.append(f"{pad}}} else {{")
                for s in stmt["else"]["body"]:
                    lines.append(self.gen_stmt(s, indent + 1))

            lines.append(f"{pad}}}")
            return "\n".join(lines)

        elif "while" in stmt:
            w_node = stmt["while"]
            cond = self.gen_expr(w_node["condition"])
            self.context_stack.append("loop")
            lines = [f"{pad}while ({cond}) {{"]
            for s in w_node["body"]:
                lines.append(self.gen_stmt(s, indent + 1))
            lines.append(f"{pad}}}")
            self.context_stack.pop()
            return "\n".join(lines)

        elif "for" in stmt:
            f_node = stmt["for"]
            init_code = self.gen_stmt(f_node["init"], 0).rstrip(";")
            cond_code = self.gen_expr(f_node["condition"])
            step_code = self.gen_stmt(f_node["step"], 0).rstrip(";")
            self.context_stack.append("loop")
            lines = [f"{pad}for ({init_code}; {cond_code}; {step_code}) {{"]
            for s in f_node["body"]:
                lines.append(self.gen_stmt(s, indent + 1))
            lines.append(f"{pad}}}")
            self.context_stack.pop()
            return "\n".join(lines)

        elif "return" in stmt:
            ctx = self.context_stack[-1] if self.context_stack else ""
            if ctx == "loop":
                return f"{pad}break;"
            elif ctx.startswith("func:"):
                ftype = ctx.split(":", 1)[1]
                return f"{pad}{self.get_error_return(ftype)}"
            return f"{pad}return;"

        elif "cpp" in stmt:
            return f"{pad}{stmt['cpp']['code']}"

        elif "asm" in stmt:
            return f'{pad}asm volatile("{stmt["asm"]["code"]}");'

        elif "func_call" in stmt or "method_call" in stmt or "unary_op" in stmt:
            return f"{pad}{self.gen_expr(stmt)};"

        elif "expression_stmt" in stmt:
            return f"{pad}{self.gen_expr(stmt['expression_stmt'])};"

        return ""

    def gen_expr(self, expr: dict, expected_type: str = None) -> str:
        if expr is None:
            return ""

        if "literal" in expr:
            lit = expr["literal"]
            ltype = lit["type"]
            val = lit["value"]

            if ltype == "String":
                if expected_type == "char" and len(val) == 1:
                    return f"'{val}'"
                return f'"{val}"'
            elif ltype == "bool":
                return "true" if val else "false"
            return str(val)

        elif "identifier" in expr:
            return expr["identifier"]

        elif "binary_op" in expr:
            b = expr["binary_op"]
            is_cmp = b["op"] in ("==", "!=", "<", ">", "<=", ">=")
            lhint = "char" if is_cmp and self.type_of(b["right"]) == "char" else None
            rhint = "char" if is_cmp and self.type_of(b["left"]) == "char" else None
            left = self.gen_expr(b["left"], expected_type=lhint)
            right = self.gen_expr(b["right"], expected_type=rhint)
            both_text = all(x.get("literal", {}).get("type") == "String" for x in (b["left"], b["right"]))
            if both_text:
                left = f"String({left})"
            return f"({left} {b['op']} {right})"

        elif "unary_op" in expr:
            u = expr["unary_op"]
            operand = self.gen_expr(u["operand"])
            if u["prefix"]:
                return f"{u['op']}({operand})"
            return f"{operand}{u['op']}"

        elif "func_call" in expr:
            fc = expr["func_call"]
            ptypes = self.func_params.get(fc["name"], [])
            args = ", ".join(
                self.gen_value(a, ptypes[i] if i < len(ptypes) else None)
                for i, a in enumerate(fc["args"]))
            return f"{fc['name']}({args})"

        elif "method_call" in expr:
            mc = expr["method_call"]
            obj = self.gen_expr(mc["object"])
            if obj == "time":
                obj = "_scp_time"
            args = ", ".join(self.gen_expr(a) for a in mc["args"])
            return f"{obj}.{mc['method']}({args})"

        elif "member_access" in expr:
            ma = expr["member_access"]
            obj = self.gen_expr(ma["object"])
            if obj == "time":
                obj = "_scp_time"
            return f"{obj}.{ma['member']}"

        elif "index_access" in expr:
            ia = expr["index_access"]
            target = self.gen_expr(ia["target"])
            index = self.gen_expr(ia["index"])
            return f"{target}[{index}]"

        elif "raw_token" in expr:
            return expr["raw_token"]

        return ""

def compile_scorpion(source_code: str, file_path: str = "main.scp") -> tuple[str | None, list[str]]:
    tokens, lex_errors = tokenize(source_code, main_file_path=file_path)
    if lex_errors:
        return None, lex_errors

    raw_ast, errors = ASTBuilder(tokens, source_code).build()
    if errors:
        return None, errors

    clean_ast = ASTRefiner().refine(raw_ast)
    cpp_code = CPPTranslator().translate(clean_ast)
    return cpp_code, []

if __name__ == "__main__":
    import sys

    if len(sys.argv) >= 3:
        input_scp = sys.argv[1]
        output_ino = sys.argv[2]

        with open(input_scp, "r", encoding="utf-8") as f:
            src = f.read()

        cpp_out, errs = compile_scorpion(src, input_scp)

        if errs:
            print(f"Compilation failed with {len(errs)} error(s):\n")
            for e in errs:
                print(e)
            sys.exit(1)
        else:
            print("Translator INFO: Compilation successful, writing C++ output to file...")
            with open(output_ino, "w", encoding="utf-8") as f:
                f.write(cpp_out)
            print(f"Compiled successfully: {input_scp} -> {output_ino}")
    else:
        print("Usage: Scorpion.exe <input.scp> <output.ino>")
