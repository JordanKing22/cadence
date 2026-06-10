// Cadence Pulse — wrist unit firmware
// Seeed XIAO ESP32-S3 + DRV2605L (I2C) + LRA coin motor + 1 tactile button.
//
// GATT contract (MUST mirror anchor/cadence/outputs/wrist_ble.py):
//   Service          6e400001-cade-4ace-9c3a-c0dec0de0001
//   PATTERN (write)  6e400002-...  bytes: 0x01-0x7B = DRV2605L ROM effect id,
//                                          0x80+n    = pause n*100 ms
//   EVENTS  (notify) 6e400003-...  1 byte: 0x01 tap, 0x02 double, 0x03 long
//
// Power: CPU at 80 MHz; BLE stays connected (patterns must land instantly).
// TODO(phase1): negotiate a long connection interval + light sleep — target
// 2-4 days on the 150 mAh cell.

#include <Arduino.h>
#include <Wire.h>
#include <NimBLEDevice.h>
#include "Adafruit_DRV2605.h"

static const char *SERVICE_UUID = "6e400001-cade-4ace-9c3a-c0dec0de0001";
static const char *PATTERN_UUID = "6e400002-cade-4ace-9c3a-c0dec0de0001";
static const char *EVENTS_UUID  = "6e400003-cade-4ace-9c3a-c0dec0de0001";

static const int BUTTON_PIN = D1;          // tactile button to GND, INPUT_PULLUP
static const uint32_t LONG_MS = 800;
static const uint32_t DOUBLE_WINDOW_MS = 450;
static const uint32_t EFFECT_MS = 180;     // matches grammar.sequence_ms()

Adafruit_DRV2605 drv;
NimBLECharacteristic *eventsChar = nullptr;

// ---- pattern queue (BLE task writes, loop() plays) -------------------------
static portMUX_TYPE mux = portMUX_INITIALIZER_UNLOCKED;
static uint8_t patternBuf[48];
static volatile size_t patternLen = 0;
static volatile bool patternPending = false;

class PatternCB : public NimBLECharacteristicCallbacks {
  void onWrite(NimBLECharacteristic *c) override {
    std::string v = c->getValue();
    taskENTER_CRITICAL(&mux);
    patternLen = min(v.size(), sizeof(patternBuf));
    memcpy(patternBuf, v.data(), patternLen);
    patternPending = true;
    taskEXIT_CRITICAL(&mux);
  }
};

class ServerCB : public NimBLEServerCallbacks {
  void onConnect(NimBLEServer *) override { Serial.println("anchor connected"); }
  void onDisconnect(NimBLEServer *) override {
    Serial.println("anchor lost — advertising");
    NimBLEDevice::startAdvertising();
  }
};

static void playPattern() {
  uint8_t local[48];
  size_t len;
  taskENTER_CRITICAL(&mux);
  len = patternLen;
  memcpy(local, patternBuf, len);
  patternPending = false;
  taskEXIT_CRITICAL(&mux);

  for (size_t i = 0; i < len; i++) {
    uint8_t b = local[i];
    if (b >= 0x80) {                        // encoded pause
      delay((b - 0x80) * 100);
    } else {                                // ROM effect
      drv.setWaveform(0, b);
      drv.setWaveform(1, 0);
      drv.go();
      delay(EFFECT_MS);
    }
  }
}

// ---- button: tap / double / long --------------------------------------------
static void notifyEvent(uint8_t code) {
  if (eventsChar != nullptr) {
    eventsChar->setValue(&code, 1);
    eventsChar->notify();
  }
  Serial.printf("event %u\n", code);
}

static void pollButton() {
  static bool wasDown = false;
  static uint32_t downAt = 0, lastTapAt = 0;
  static bool longFired = false, tapArmed = false;

  bool down = digitalRead(BUTTON_PIN) == LOW;
  uint32_t now = millis();

  if (down && !wasDown) { downAt = now; longFired = false; }
  if (down && !longFired && now - downAt >= LONG_MS) {
    longFired = true;
    tapArmed = false;
    notifyEvent(0x03);                      // long: read pending memos
  }
  if (!down && wasDown && !longFired) {
    if (tapArmed && now - lastTapAt <= DOUBLE_WINDOW_MS) {
      tapArmed = false;
      notifyEvent(0x02);                    // double: "five more minutes"
    } else {
      tapArmed = true;
      lastTapAt = now;
    }
  }
  if (tapArmed && now - lastTapAt > DOUBLE_WINDOW_MS) {
    tapArmed = false;
    notifyEvent(0x01);                      // single tap: ACK
  }
  wasDown = down;
}

void setup() {
  Serial.begin(115200);
  setCpuFrequencyMhz(80);
  pinMode(BUTTON_PIN, INPUT_PULLUP);

  Wire.begin();                             // XIAO ESP32-S3: SDA=D4, SCL=D5
  if (!drv.begin(&Wire)) {
    Serial.println("DRV2605L not found — check wiring");
  }
  drv.selectLibrary(6);                     // LRA effect library
  drv.useLRA();
  drv.setMode(DRV2605_MODE_INTTRIG);

  NimBLEDevice::init("CadencePulse");
  NimBLEServer *server = NimBLEDevice::createServer();
  server->setCallbacks(new ServerCB());
  NimBLEService *svc = server->createService(SERVICE_UUID);

  NimBLECharacteristic *pattern = svc->createCharacteristic(
      PATTERN_UUID, NIMBLE_PROPERTY::WRITE | NIMBLE_PROPERTY::WRITE_NR);
  pattern->setCallbacks(new PatternCB());
  eventsChar = svc->createCharacteristic(EVENTS_UUID, NIMBLE_PROPERTY::NOTIFY);

  svc->start();
  NimBLEAdvertising *adv = NimBLEDevice::getAdvertising();
  adv->addServiceUUID(SERVICE_UUID);
  adv->start();
  Serial.println("CadencePulse advertising");

  // boot signature: OK (soft bump) so you know it's alive on the wrist
  drv.setWaveform(0, 7); drv.setWaveform(1, 0); drv.go();
}

void loop() {
  if (patternPending) playPattern();
  pollButton();
  delay(8);
}
