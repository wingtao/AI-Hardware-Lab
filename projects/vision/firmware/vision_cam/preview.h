#pragma once
#include <lwip/sockets.h>

// One optional, same-port MJPEG preview. Keep a socket reference after the
// WebServer handler returns so loop() can still service USB and /capture.
namespace preview {
NetworkClient viewer;
bool active = false;
uint32_t lastFrame = 0;
constexpr uint32_t interval = 84;  // at most ~12 fps

void closeStream() {
  if (active) viewer.stop();
  active = false;
}

// Do not hold a camera buffer indefinitely for a stalled client.
bool writeAll(const uint8_t *data, size_t size, uint32_t start) {
  while (size && millis() - start < 800) {
    int n = send(viewer.fd(), data, size, MSG_DONTWAIT);
    if (n < 0 && (errno == EAGAIN || errno == EWOULDBLOCK)) {
      delay(2);
      continue;
    }
    if (n <= 0) return false;
    data += n;
    size -= n;
  }
  return size == 0;
}

void startStream(NetworkClient &client) {
  closeStream();
  viewer = client;
  active = true;
  viewer.setNoDelay(true);
  const char header[] = "HTTP/1.1 200 OK\r\n"
      "Content-Type: multipart/x-mixed-replace; boundary=visionframe\r\n"
      "Cache-Control: no-store\r\nConnection: close\r\n\r\n";
  if (!writeAll((const uint8_t *)header, sizeof(header)-1, millis())) closeStream();
  lastFrame = millis() - interval;
}

void tick() {
  if (!active || millis() - lastFrame < interval) return;
  if (!viewer.connected()) { closeStream(); return; }
  lastFrame = millis();
  camera_fb_t *frame = esp_camera_fb_get();
  if (!frame) { closeStream(); return; }
  char part[96];
  int len = snprintf(part, sizeof(part),
      "--visionframe\r\nContent-Type: image/jpeg\r\nContent-Length: %u\r\n\r\n", (unsigned)frame->len);
  bool ok = len > 0 && len < sizeof(part) && frame->len <= 524288 &&
      writeAll((const uint8_t *)part, len, lastFrame) &&
      writeAll(frame->buf, frame->len, lastFrame) &&
      writeAll((const uint8_t *)"\r\n", 2, lastFrame);
  esp_camera_fb_return(frame);
  if (!ok) closeStream();
}
}
