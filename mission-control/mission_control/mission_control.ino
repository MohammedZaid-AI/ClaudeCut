/*
  Mission Control display for the Claude signboard project.

  Hardware: Arduino Uno with the LCD Keypad Shield stacked on top
  (16x2 screen, five buttons: Select, Left, Up, Down, Right, all read
  from a single analog pin, which is how this shield works).

  What it does:
  - Listens on the USB serial port for status lines sent from your
    laptop (for example from a small Python script, and later from
    Claude Code itself).
  - Shows that status on the LCD, two lines at a time.
  - The SELECT button is your manual safety trigger. It only does
    anything while the status is READY. Press it, and the Arduino
    sends the word START back over serial. Nothing on the machine
    should ever start cutting until your own code sees that message.
  - The Arduino's own onboard LED, pin 13, needs no extra wiring.
    It blinks while busy, turns solid once ready, and turns off once
    done.

  Serial protocol, plain text, one line at a time, 9600 baud.

  Laptop sends to Arduino:
    STATUS:<line1>|<line2>     example: STATUS:Designing|ZAID BAKERY
    READY:<line1>|<line2>      example: READY:File ready|Press SELECT
    DONE:<line1>|<line2>       example: DONE:Cut finished|Nice work

  Arduino sends to laptop:
    START                      sent once, only when SELECT is pressed
                                while the status is READY
*/

#include <LiquidCrystal.h>
#include <SoftwareSerial.h>

// Second serial port for the ESP32 link, on the labeled analog sockets.
// A1 listens (connect the ESP32 TX wire here). A2 talks (later, through a
// resistor divider, to the ESP32 RX). A1 and A2 are free on the LCD Keypad
// Shield, only A0 is used by the buttons.
SoftwareSerial link(A1, A2);

// Standard pin wiring for the common LCD Keypad Shield. No extra
// wiring needed, this matches the board as soon as it is stacked on.
LiquidCrystal lcd(8, 9, 4, 5, 6, 7);

const int LED_PIN = 13;
const int BUTTON_PIN = A0;

enum State { BUSY, READY, DONE_STATE };
State state = BUSY;

unsigned long lastBlink = 0;
bool ledOn = false;
bool wasPressed = false;

String serialBuffer = "";
String linkBuffer = "";

void setup() {
  Serial.begin(9600);
  link.begin(9600);
  lcd.begin(16, 2);
  pinMode(LED_PIN, OUTPUT);
  showLines("Claude Mission", "Control ready");
}

void loop() {
  readPort(Serial, serialBuffer);   // from the laptop
  readPort(link, linkBuffer);       // from the ESP32
  updateLed();
  checkButton();
}

void readPort(Stream &port, String &buf) {
  while (port.available()) {
    char c = port.read();
    if (c == '\n') {
      handleLine(buf);
      buf = "";
    } else if (c != '\r') {
      if (buf.length() < 60) buf += c;
    }
  }
}

void handleLine(String line) {
  line.trim();
  if (line.startsWith("STATUS:")) {
    state = BUSY;
    showPair(line.substring(7));
  } else if (line.startsWith("READY:")) {
    state = READY;
    showPair(line.substring(6));
  } else if (line.startsWith("DONE:")) {
    state = DONE_STATE;
    showPair(line.substring(5));
  }
}

void showPair(String payload) {
  int sep = payload.indexOf('|');
  String line1 = sep >= 0 ? payload.substring(0, sep) : payload;
  String line2 = sep >= 0 ? payload.substring(sep + 1) : "";
  showLines(line1, line2);
}

void showLines(String line1, String line2) {
  lcd.clear();
  lcd.setCursor(0, 0);
  lcd.print(line1.substring(0, 16));
  lcd.setCursor(0, 1);
  lcd.print(line2.substring(0, 16));
}

void updateLed() {
  if (state == BUSY) {
    if (millis() - lastBlink > 400) {
      lastBlink = millis();
      ledOn = !ledOn;
      digitalWrite(LED_PIN, ledOn ? HIGH : LOW);
    }
  } else if (state == READY) {
    digitalWrite(LED_PIN, HIGH);
  } else {
    digitalWrite(LED_PIN, LOW);
  }
}

// These threshold numbers are the well known values for this exact
// shield. If your buttons do not register right, print the raw
// analogRead(A0) value over serial once to check your board agrees.
int readButton() {
  int v = analogRead(BUTTON_PIN);
  if (v < 60) return 1;    // RIGHT
  if (v < 200) return 2;   // UP
  if (v < 400) return 3;   // DOWN
  if (v < 600) return 4;   // LEFT
  if (v < 800) return 5;   // SELECT
  return 0;                // nothing pressed
}

void checkButton() {
  int b = readButton();
  bool pressedNow = (b != 0);
  if (pressedNow && !wasPressed && b == 5 && state == READY) {
    Serial.println("START");
    link.println("START");
    showLines("Starting...", "Hands clear!");
  }
  wasPressed = pressedNow;
}
