/*
 * AstroSync ESP32 wireless UDP receiver (optional future expansion).
 *
 * Receives the compact binary CRC-8 frames produced by:
 *   python3 -m astrosync run --transport udp --udp-host <ESP32_IP> --udp-port 7777
 *
 * Requires a classic ESP32 DevKit (16 LEDC PWM channels — avoid ESP32-C3 if
 * driving 2 full projectors independently, as C3 only has 6 LEDC channels).
 * Fill in your Wi-Fi credentials locally before flashing; never commit secrets.
 */

#include <WiFi.h>
#include <WiFiUdp.h>

static const char* WIFI_SSID = "REPLACE_WITH_WIFI_NAME";
static const char* WIFI_PASS = "REPLACE_WITH_WIFI_PASSWORD";
static const uint16_t UDP_PORT = 7777;

static const uint8_t SYNC_1 = 0xAA;
static const uint8_t SYNC_2 = 0x55;
static const uint8_t PROTO_VER = 0x01;
static const uint8_t CH_PER_PROJ = 5;

// GPIO pins routed to logic-level N-MOSFET gates (never directly to LEDs/laser).
static const int PINS[2][5] = {
  { 16, 17, 18, 19, 21 },  // Projector A: R, G, B, Motor, Laser
  { 22, 23, 25, 26, 27 },  // Projector B: R, G, B, Motor, Laser
};

WiFiUDP udp;
uint8_t packetBuf[128];

uint8_t crc8(const uint8_t* data, size_t len) {
  uint8_t crc = 0;
  for (size_t i = 0; i < len; i++) {
    crc ^= data[i];
    for (int bit = 0; bit < 8; bit++) {
      crc = (crc & 0x80) ? (uint8_t)((crc << 1) ^ 0x07) : (uint8_t)(crc << 1);
    }
  }
  return crc;
}

void writeChannel(int proj, int ch, uint8_t value) {
  int ledcChannel = proj * 5 + ch;
  ledcWrite(ledcChannel, value);
}

void setup() {
  Serial.begin(115200);
  // Start every output safely at zero before connecting to Wi-Fi.
  for (int p = 0; p < 2; p++) {
    for (int c = 0; c < 5; c++) {
      int ledcChannel = p * 5 + c;
      ledcSetup(ledcChannel, 250, 8);
      ledcAttachPin(PINS[p][c], ledcChannel);
      ledcWrite(ledcChannel, 0);
    }
  }

  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  while (WiFi.status() != WL_CONNECTED) {
    delay(250);
  }
  Serial.print("AstroSync ESP32 ready at ");
  Serial.println(WiFi.localIP());
  udp.begin(UDP_PORT);
}

void loop() {
  int size = udp.parsePacket();
  if (size <= 0 || size > (int)sizeof(packetBuf)) {
    return;
  }
  int len = udp.read(packetBuf, sizeof(packetBuf));
  if (len < 5 + CH_PER_PROJ + 1) return;
  if (packetBuf[0] != SYNC_1 || packetBuf[1] != SYNC_2 || packetBuf[2] != PROTO_VER) return;

  uint8_t count = packetBuf[4];
  int expected = 5 + count * CH_PER_PROJ + 1;
  if (count < 1 || len != expected) return;

  uint8_t gotCrc = packetBuf[len - 1];
  if (gotCrc != crc8(packetBuf, len - 1)) return;

  int activeCount = count < 2 ? count : 2;
  for (int p = 0; p < activeCount; p++) {
    int base = 5 + p * CH_PER_PROJ;
    for (int c = 0; c < CH_PER_PROJ; c++) {
      writeChannel(p, c, packetBuf[base + c]);
    }
  }
}
