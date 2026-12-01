"""
Quick test script for the Mission Control Arduino sketch.

Run this on your laptop, not here. It needs pyserial:
    pip install pyserial

Before running:
1. Upload mission_control/mission_control.ino to the Arduino using the
   Arduino IDE (board: Arduino Uno).
2. Close the Arduino IDE's Serial Monitor if it is open, only one
   program can use the serial port at a time.
3. Find your Arduino's port and set PORT below.
   Windows: Device Manager, under Ports (COM & LPT), something like COM5.
   Mac/Linux: usually /dev/tty.usbmodemXXXX or /dev/ttyACM0.

What it does: sends a fake "designing" then "ready" status to the LCD,
then waits for you to physically press SELECT on the shield, the same
way the real system will wait for you before any machine ever starts
cutting.
"""

import serial
import time

PORT = "COM5"   # <-- change this to your Arduino's actual port
BAUD = 9600


def send(ser, line):
    ser.write((line + "\n").encode())
    print(f"-> sent: {line}")


def main():
    ser = serial.Serial(PORT, BAUD, timeout=1)
    time.sleep(2)  # Arduino resets when the serial port opens, give it a moment

    send(ser, "STATUS:Designing|ZAID BAKERY")
    time.sleep(3)
    send(ser, "READY:File ready|Press SELECT")

    print("Now press SELECT on the shield...")
    while True:
        line = ser.readline().decode(errors="ignore").strip()
        if line == "START":
            print("Got START from the Arduino. This is the exact moment")
            print("the real system would tell the machine to begin.")
            time.sleep(2)
            send(ser, "DONE:Cut finished|Nice work")
            break
        elif line:
            print("Arduino said:", line)


if __name__ == "__main__":
    main()
