#pragma once
#include <Preferences.h>

// GOOUUU ESP32-S3-CAM V1.5 only. References and orientation in technical/hardware.md.
constexpr int pins[] = {
  11, 9, 8, 10, 12, 18, 17, 16,  // D0..D7 (Y2..Y9)
  15, 13, 6, 7,                   // XCLK, PCLK, VSYNC, HREF
  4, 5, -1, -1                    // SDA, SCL, PWDN, RESET
};

namespace provisioning {
Preferences prefs;
String line;
String pending;
String state = "BOOT";
uint32_t attempted;
bool connecting = false;
uint16_t sensorId = 0;

void status() {
  if (sensorId) Serial.printf("VISION/1 SENSOR %04x\n", sensorId);
  Serial.printf("VISION/1 %s\n", state.c_str());
}

void change(const String &next) {
  state = next;
  status();
}

bool decode(const String &hex, char *out, size_t capacity) {
  if (hex.isEmpty() || hex.length() % 2 || hex.length() / 2 >= capacity) return false;
  const char *digits = "0123456789abcdef";
  for (size_t i = 0; i < hex.length(); i += 2) {
    const char *a = strchr(digits, hex[i]);
    const char *b = strchr(digits, hex[i+1]);
    if (!a || !b || a == digits+16 || b == digits+16) return false;
    out[i/2] = (a - digits) * 16 + (b - digits);
    if (!out[i/2]) return false;
  }
  out[hex.length()/2] = 0;
  return true;
}

// This serial protocol is local to UART0. Hex frames delimit UTF-8, not encryption.
// Store one record only after a successful connection. Never print credentials.
void join(const String &pair, bool save) {
  int split = pair.indexOf(' ');
  char name[33], pass[64];
  if (split < 1 || !decode(pair.substring(0, split), name, sizeof(name)) ||
      !decode(pair.substring(split+1), pass, sizeof(pass)) || strlen(pass) < 8) {
    Serial.println("VISION/1 INVALID");
    return;
  }
  pending = save ? pair : "";
  connecting = true;
  attempted = millis();
  WiFi.begin(name, pass);
  change("JOIN");
}

void begin() {
  WiFi.persistent(false);
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  if (!prefs.begin("vision-cam", false)) { change("ERR NVS"); return; }
  String pair = prefs.getString("net", "");
  change("IDLE");
  if (!pair.isEmpty()) join(pair, false);
}

void poll(bool ready) {
  while (Serial.available()) {
    char ch = Serial.read();
    if (ch == '\n') {
      if (line == "VISION?") status();
      else if (ready && !state.startsWith("ERR") && line.startsWith("VISION WIFI ")) {
        if (connecting || WiFi.status()==WL_CONNECTED) {
          WiFi.setAutoReconnect(false);
          WiFi.disconnect();
          delay(150);
          WiFi.setAutoReconnect(true);
        }
        join(line.substring(12), true);
      } else if (ready && line == "VISION FORGET") {
        WiFi.setAutoReconnect(false);
        WiFi.disconnect();
        pending = "";
        connecting = false;
        change(prefs.clear() ? "IDLE" : "ERR NVS");
        WiFi.setAutoReconnect(true);
      }
      line = "";
    } else if (ch != '\r') {
      if (line.length() >= 220) line = "!";
      else line += ch;
    }
  }
  if (connecting && WiFi.status() != WL_CONNECTED && millis()-attempted > 25000) {
    connecting = false;
    pending = "";
    WiFi.disconnect();
    change("TIMEOUT");
  }
}

void online() {
  connecting = false;
  bool saved = pending.isEmpty() || prefs.putString("net", pending) == pending.length();
  pending = "";
  change(String(saved ? "IP " : "UNSAVED ") + WiFi.localIP().toString());
}
}
