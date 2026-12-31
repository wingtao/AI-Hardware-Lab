#include <WiFi.h>
#include <WebServer.h>
#include <esp_camera.h>
#include "preview.h"
#if defined(VISION_GOOUUU_V15)
#include "goouuu_v15.h"
#elif __has_include("config.h")
#include "config.h"
#else
#include "config.example.h"
#endif

WebServer http(80);

void capture() {
  camera_fb_t *frame = esp_camera_fb_get();
  if (!frame) {
    http.send(503, "text/plain", "Camera capture failed");
    return;
  }
  http.sendHeader("Cache-Control", "no-store");
  http.sendHeader("X-Vision-Stream", "mjpeg-v1");
  http.setContentLength(frame->len);
  http.send(200, "image/jpeg", "");
  http.client().write(frame->buf, frame->len);
  esp_camera_fb_return(frame);
}

bool configured() {
  static_assert(sizeof(pins)/sizeof(int) == 16, "Expected 16 pin entries");
  for (int i=0; i<16; ++i) {
    if (i>=14 && pins[i]==-1) continue;
    if (pins[i]<0 || pins[i]>48) return false;
    for (int j=0; j<i; ++j) if (pins[i]==pins[j]) return false;
  }
#ifdef VISION_GOOUUU_V15
  return true;
#else
  return strlen(WIFI_NAME)>0 && strlen(WIFI_PASSWORD)>=8;
#endif
}

bool ready = false;
void setup() {
  Serial.begin(115200);
  delay(1500);
#ifdef VISION_GOOUUU_V15
  Serial.printf("VISION/1 MEMORY %u %u\n", ESP.getFlashChipSize(), ESP.getPsramSize());
  if (!configured() || ESP.getFlashChipSize()!=16777216 || !psramFound() || ESP.getPsramSize()<8000000) {
    provisioning::change("ERR MEMORY");
    return;
  }
#else
  if (!configured() || !psramFound()) {
    Serial.println("STOP: check config.h, pin table and PSRAM");
    return;
  }
#endif
  camera_config_t c = {};
  c.ledc_channel=LEDC_CHANNEL_0;
  c.ledc_timer=LEDC_TIMER_0;
  c.pin_d0=pins[0]; c.pin_d1=pins[1]; c.pin_d2=pins[2]; c.pin_d3=pins[3];
  c.pin_d4=pins[4]; c.pin_d5=pins[5]; c.pin_d6=pins[6]; c.pin_d7=pins[7];
  c.pin_xclk=pins[8]; c.pin_pclk=pins[9];
  c.pin_vsync=pins[10]; c.pin_href=pins[11];
  c.pin_sccb_sda=pins[12]; c.pin_sccb_scl=pins[13];
  c.pin_pwdn=pins[14]; c.pin_reset=pins[15];
  c.xclk_freq_hz=20000000;
  c.pixel_format=PIXFORMAT_JPEG;
  c.frame_size=FRAMESIZE_VGA;
  c.jpeg_quality=14;
  c.fb_count=2;
  c.fb_location=CAMERA_FB_IN_PSRAM;
  c.grab_mode=CAMERA_GRAB_LATEST;
  esp_err_t err=esp_camera_init(&c);
  if (err!=ESP_OK) {
#ifdef VISION_GOOUUU_V15
    provisioning::change("ERR CAMERA " + String(err, HEX));
#else
    Serial.printf("Camera init failed: %x\n", err);
#endif
    return;
  }
#ifdef VISION_GOOUUU_V15
  sensor_t *sensor = esp_camera_sensor_get();
  camera_fb_t *test = esp_camera_fb_get();
  bool valid = test && test->format==PIXFORMAT_JPEG && test->len>=4 &&
               test->buf[0]==0xff && test->buf[1]==0xd8 &&
               test->buf[test->len-2]==0xff && test->buf[test->len-1]==0xd9;
  if (test) esp_camera_fb_return(test);
  if (!sensor || !valid) { provisioning::change("ERR JPEG"); return; }
  provisioning::sensorId = sensor->id.PID;
  provisioning::begin();
#else
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_NAME, WIFI_PASSWORD);
#endif
  http.on("/capture", HTTP_GET, capture);
  http.on("/stream", HTTP_GET, []() { preview::startStream(http.client()); });
  ready=true;
}

void loop() {
  static bool serving=false;
#ifdef VISION_GOOUUU_V15
  provisioning::poll(ready);
  if (serving && (provisioning::connecting || provisioning::state == "IDLE")) {
    preview::closeStream();
    http.stop();
    serving = false;
  }
  if (!ready) { delay(10); return; }
#else
  if (!ready) { delay(500); return; }
#endif
  if (WiFi.status()!=WL_CONNECTED) {
    preview::closeStream();
    if (serving) http.stop();
    serving=false;
#ifdef VISION_GOOUUU_V15
    if (provisioning::state.startsWith("IP ") || provisioning::state.startsWith("UNSAVED "))
      provisioning::change("LOST");
    delay(10);
#else
    Serial.println("Waiting for WiFi");
    delay(1000);
#endif
    return;
  }
  if (!serving) {
    http.begin();
#ifdef VISION_GOOUUU_V15
    provisioning::online();
#else
    Serial.printf("http://%s/capture\n", WiFi.localIP().toString().c_str());
#endif
    serving=true;
  }
  http.handleClient();
  preview::tick();
  delay(2);
}
