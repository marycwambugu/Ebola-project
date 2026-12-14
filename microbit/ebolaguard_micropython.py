# EbolaGuard wearable — MicroPython version for https://python.microbit.org
# Same behaviour as the MakeCode version.
from microbit import *
import music

FEVER_C = 38
muted = False
fever_count = 0

while True:
    if button_a.was_pressed():
        display.scroll(str(temperature()))
    if button_b.was_pressed():
        muted = not muted
        display.show("M" if muted else "S")
        sleep(500)

    temp = temperature()
    print("temp:" + str(temp))          # read by bridge/serial_bridge.py

    if temp >= FEVER_C:
        fever_count += 1
        display.show(Image.NO)
        if not muted:
            if fever_count >= 3:        # sustained fever: siren
                for _ in range(3):
                    music.pitch(988, 150)
                    music.pitch(659, 150)
            else:
                music.pitch(880, 300)
    else:
        fever_count = 0
        display.show(Image.YES)

    sleep(1000)
