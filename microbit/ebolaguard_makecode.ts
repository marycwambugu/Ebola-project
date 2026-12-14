// EbolaGuard wearable — paste into the JavaScript tab at https://makecode.microbit.org
// (switch to Blocks afterwards if you want to see it as blocks)
//
//  - Reads the temperature every second
//  - >= 38 °C: shows an X and beeps; 3 high readings in a row = louder siren
//  - Button A: show the current temperature
//  - Button B: mute / unmute the beeper
//  - Sends "temp:NN" over serial so the Python bridge can forward it to FastAPI

let FEVER_C = 38
let muted = false
let feverCount = 0

input.onButtonPressed(Button.A, function () {
    basic.showNumber(input.temperature())
})

input.onButtonPressed(Button.B, function () {
    muted = !(muted)
    if (muted) {
        basic.showString("M")
    } else {
        basic.showString("S")
    }
})

basic.forever(function () {
    let temp = input.temperature()
    serial.writeValue("temp", temp)

    if (temp >= FEVER_C) {
        feverCount += 1
        basic.showIcon(IconNames.No)
        if (!(muted)) {
            if (feverCount >= 3) {
                // sustained fever: siren
                for (let i = 0; i < 3; i++) {
                    music.playTone(988, music.beat(BeatFraction.Quarter))
                    music.playTone(659, music.beat(BeatFraction.Quarter))
                }
            } else {
                music.playTone(880, music.beat(BeatFraction.Half))
            }
        }
    } else {
        feverCount = 0
        basic.showIcon(IconNames.Yes)
    }
    basic.pause(1000)
})
