#pragma once
// Copy to config.h. Never commit it. Use a private 2.4 GHz network.
#define WIFI_NAME ""
#define WIFI_PASSWORD ""
// Replace every -99 using the seller's pin table. D0..D7 correspond to Y2..Y9.
// Only PWDN and RESET may be -1 if not connected.
constexpr int pins[] = {
  -99, -99, -99, -99, -99, -99, -99, -99, // D0..D7
  -99, -99, -99, -99, // XCLK, PCLK, VSYNC, HREF
  -99, -99, -99, -99  // SCCB SDA, SCL, PWDN, RESET
};
