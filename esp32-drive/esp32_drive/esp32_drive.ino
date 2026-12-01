// ESP32-S3 fake pen drive with Mission Control link
// Plug the board into a laptop or the machine and it shows up as a USB
// drive named CLAUDECN with one file on it: JOB.TAP
//
// It also sends status lines out of its TX pin to the Arduino Mission
// Control box, which shows them on its screen.
//
// The onboard RGB LED (GPIO 48) shows what is happening:
//   blue   = waiting for a computer or machine
//   green  = drive is connected and ready
//   white flash = the host is reading the file
//   purple = the Arduino sent START back
//
// Wiring to the Arduino (one way link first):
//   ESP32 pin TX  ->  Arduino shield socket A1
//   ESP32 pin GND ->  Arduino GND
//
// Arduino IDE settings (Tools menu):
//   Board: ESP32S3 Dev Module
//   USB Mode: USB OTG TinyUSB
//   USB CDC On Boot: Disabled
//   Flash Size: 4MB
//   PSRAM: QSPI PSRAM
//   CPU Frequency: 80MHz  (keeps the chip cool)

#include "USB.h"
#include "USBMSC.h"
#include "disk_image.h"

#define LED_PIN 48

USBMSC msc;

// Working copy of the disk in RAM, so the host can also write to it.
static uint8_t disk[DISK_SECTOR_COUNT][DISK_SECTOR_SIZE];

static volatile unsigned long lastReadMs = 0;
static volatile bool hostConnected = false;

static int32_t onRead(uint32_t lba, uint32_t offset, void* buffer, uint32_t bufsize) {
  if (lba >= DISK_SECTOR_COUNT) return -1;
  memcpy(buffer, disk[lba] + offset, bufsize);
  lastReadMs = millis();
  return bufsize;
}

static int32_t onWrite(uint32_t lba, uint32_t offset, uint8_t* buffer, uint32_t bufsize) {
  if (lba >= DISK_SECTOR_COUNT) return -1;
  memcpy(disk[lba] + offset, buffer, bufsize);
  return bufsize;
}

static bool onStartStop(uint8_t power_condition, bool start, bool load_eject) {
  return true;
}

static void usbEvent(void* arg, esp_event_base_t base, int32_t id, void* data) {
  if (base != ARDUINO_USB_EVENTS) return;
  if (id == ARDUINO_USB_STARTED_EVENT || id == ARDUINO_USB_RESUME_EVENT) hostConnected = true;
  if (id == ARDUINO_USB_STOPPED_EVENT || id == ARDUINO_USB_SUSPEND_EVENT) hostConnected = false;
}

static bool lastHostState = false;
static unsigned long lastReadReport = 0;
static unsigned long startFlashUntil = 0;
static String rx = "";

void sendStatus(const char* kind, const char* line1, const char* line2) {
  Serial.print(kind);
  Serial.print(':');
  Serial.print(line1);
  Serial.print('|');
  Serial.println(line2);
}

void setup() {
  // With USB CDC On Boot disabled, Serial is the hardware UART on the pins
  // marked TX and RX. This is the link to the Arduino.
  Serial.begin(9600);

  memcpy(disk, disk_image, sizeof(disk));

  neopixelWrite(LED_PIN, 0, 0, 40);  // blue: waiting

  USB.onEvent(usbEvent);

  msc.vendorID("CLAUDE");
  msc.productID("CNC DRIVE");
  msc.productRevision("1.0");
  msc.onRead(onRead);
  msc.onWrite(onWrite);
  msc.onStartStop(onStartStop);
  msc.mediaPresent(true);
  msc.begin(DISK_SECTOR_COUNT, DISK_SECTOR_SIZE);

  USB.begin();

  delay(500);
  sendStatus("STATUS", "ESP32 started", "Waiting for host");
}

void loop() {
  // Tell the Arduino when the host connects or leaves.
  if (hostConnected != lastHostState) {
    lastHostState = hostConnected;
    if (hostConnected) sendStatus("READY", "Drive ready", "JOB.TAP on drive");
    else sendStatus("STATUS", "Drive removed", "Waiting for host");
  }

  // Tell the Arduino when the file is being read, at most every 3 seconds.
  if (millis() - lastReadMs < 80 && millis() - lastReadReport > 3000) {
    lastReadReport = millis();
    sendStatus("STATUS", "File being read", "Do not unplug");
  }

  // Listen for START coming back from the Arduino (needs the return wire).
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n') {
      rx.trim();
      if (rx == "START") startFlashUntil = millis() + 2000;
      rx = "";
    } else if (c != '\r' && rx.length() < 40) {
      rx += c;
    }
  }

  if (millis() < startFlashUntil) {
    neopixelWrite(LED_PIN, 40, 0, 40);     // purple: START received
  } else if (millis() - lastReadMs < 80) {
    neopixelWrite(LED_PIN, 40, 40, 40);    // white flash: being read
  } else if (hostConnected) {
    neopixelWrite(LED_PIN, 0, 40, 0);      // green: connected
  } else {
    neopixelWrite(LED_PIN, 0, 0, 40);      // blue: waiting
  }
  delay(20);
}
