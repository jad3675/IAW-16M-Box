// What a rev D board has beyond rev B: GPS, motion chip, card slot, spare inputs, button, supply
// reading, CAN, and room in flash for rides. main.cpp finds out which board it is on (the second
// ADC answers or it does not) and, on a rev D, hands the rest to this file.
//
// On a rev B none of the tasks here are started and no pin a rev B does not have is touched.
#pragma once
#include <Arduino.h>
#include <WiFi.h>
#include "m16_aim.h"
#include "m16_extra.h"
#include "m16_scale.h"

namespace revd {

/**
 * Starts whatever the board has. [revD]: the second ADC answered. [send] puts a frame on its way
 * to a phone and the wifi page, and must not block. Call once, from setup().
 */
void begin(bool revD, void (*send)(const uint8_t* frame, uint8_t len));

m16::Board board();

/** Every finished ECU sample, from the ECU's task. Never waits: a full queue drops the sample from the log, and counts it. */
void sample(const m16::Snapshot& s);

/** The spare inputs, from the task that owns the first I2C bus: millivolts at the plug for channels 0 to 3, or not answering. */
void spareInputs(const int16_t mv[4], bool ok);

/** Road speed and gear for the AiM stream. */
m16::aim::Road road();

/** True on a rev D, where the AiM packets go out through the pulse generator because the GPS receiver has the UART. */
bool ownsAim();
void aimWrite(const uint8_t packet[5]);

/** A line from the serial port. True if it was one of this file's commands and has been answered. */
bool command(const char* line, bool benching);

/** A GET request for the rides page, a ride, or a setting. True if it was answered. */
bool http(WiFiClient& c, const String& request);

}  // namespace revd
