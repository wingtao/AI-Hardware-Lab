// XIAO ESP32S3 Sense, Arduino-ESP32 3.2.0
#include <ESP_I2S.h>
#include <HTTPClient.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <time.h>
#include "config.h"

I2SClass mic;
uint8_t pcm[96000];
bool armed = false;

void setup() {
  Serial.begin(115200);
  pinMode(D0, INPUT_PULLUP);
  pinMode(LED_BUILTIN, OUTPUT);
  digitalWrite(LED_BUILTIN, HIGH);
  WiFi.begin(ssid, password);
  configTime(0, 0, "pool.ntp.org", "time.cloudflare.com");
}

void loop() {
  delay(20);
  if (digitalRead(D0) == HIGH) {
    armed = true;
    return;
  }
  if (!armed) return;
  armed = false;
  if (WiFi.status() != WL_CONNECTED || time(nullptr) < 1700000000) {
    Serial.println("Check WiFi and NTP, then toggle OFF/ON");
    return;
  }
  mic.setPinsPdmRx(42, 41);
  if (!mic.begin(I2S_MODE_PDM_RX, 16000, I2S_DATA_BIT_WIDTH_16BIT, I2S_SLOT_MODE_MONO)) {
    Serial.println("PDM failed");
    return;
  }
  digitalWrite(LED_BUILTIN, LOW);
  size_t n = 0;
  while (n < sizeof(pcm) && digitalRead(D0) == LOW) {
    if (mic.readBytes((char*)pcm + n, 640) != 640) break;
    n += 640;
  }
  mic.end();
  digitalWrite(LED_BUILTIN, HIGH);
  if (n == sizeof(pcm) && digitalRead(D0) == LOW) {
    WiFiClientSecure tls;
    tls.setCACert(rootCA);
    HTTPClient http;
    if (http.begin(tls, endpoint)) {
      http.addHeader("Authorization", String("Bearer ") + token);
      http.addHeader("Content-Type", "application/octet-stream");
      Serial.printf("POST result: %d\n", http.POST(pcm, sizeof(pcm)));
      http.end();
    }
  } else {
    Serial.println("Clip discarded");
  }
  memset(pcm, 0, sizeof(pcm));
}
