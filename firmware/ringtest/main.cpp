// A small program for the emulator, not for a box: it runs the ride log's flash code
// (src/log_flash.h and the ring in lib/m16box) on an ESP32 with the box's own partition table, on
// a 4 MB chip and a 16 MB one. The box's firmware itself cannot run in the emulator, which has no
// Bluetooth. host/ring_emulated.py starts this and reads what it prints.
//
// Each start adds one ride of 300 rows and says what the ring then holds, so two starts on the
// same chip show that the ring is found again where it was left.
#include <Arduino.h>
#include "../src/log_flash.h"

namespace {
LogFlash flash;
m16::ride::Ring ring(flash);
}

void setup() {
    using namespace m16;
    Serial.begin(115200);
    delay(200);
    uint32_t headerSize = esp_flash_default_chip ? esp_flash_default_chip->size : 0;
    bool room = flash.begin();
    Serial.printf("\n@chip header=%u physical=%u room=%d length=%u\n", unsigned(headerSize), unsigned(flash.physical), room, unsigned(flash.length));
    if (!room || !ring.begin()) { Serial.println("@ring none"); Serial.println("@done"); return; }

    // the first megabyte of the space must not have been disturbed by anything else: it starts blank or holds our sectors
    static ride::Ride list[24];
    int before = ring.rides(list, 24);
    uint32_t id = ring.maxRide() + 1;
    ring.start(id);
    uint8_t rec[ride::RECORD];
    ride::Row row;
    row.ecu.polling = true;
    for (uint32_t i = 0; i < 300; i++) {
        row.timeMs = i * 33;
        row.ecu.revWord = uint16_t(15000000u / (3000 + i));
        row.fix.valid = true;
        row.fix.lat1e7 = 481173000 + int32_t(i);
        ride::pack(row, rec);
        ring.append(rec);
    }
    ring.stop();
    int after = ring.rides(list, 24);
    static uint8_t sector[ride::Flash::SECTOR];
    uint32_t back = 0, firstMs = 9, lastMs = 9, wrong = 0;
    if (after > 0) {
        ride::Ring::Reader reader(ring, list[after - 1], sector);
        while (reader.next(row)) {
            if (back == 0) firstMs = row.timeMs;
            lastMs = row.timeMs;
            if (row.timeMs != back * 33 || row.fix.lat1e7 != 481173000 + int32_t(back) || row.ecu.revWord != uint16_t(15000000u / (3000 + back))) wrong++;
            back++;
        }
    }
    Serial.printf("@ring sectors=%u before=%d after=%d id=%u back=%u first=%u last=%u wrong=%u written=%u failed=%u\n", unsigned(ring.sectors()), before, after,
                  unsigned(id), unsigned(back), unsigned(firstMs), unsigned(lastMs), unsigned(wrong), unsigned(ring.written), unsigned(ring.failed));

    // the far end of the chip: the last sector can be erased, written and read
    uint32_t far = flash.length - ride::Flash::SECTOR;
    uint8_t out[32], in[32];
    for (int i = 0; i < 32; i++) out[i] = uint8_t(0xA0 + i);
    bool ok = flash.erase(far) && flash.write(far + 100, out, 32) && flash.read(far + 100, in, 32) && !memcmp(in, out, 32);
    bool blank = flash.erase(far) && flash.read(far + 100, in, 32) && in[0] == 0xFF && in[31] == 0xFF;
    Serial.printf("@far at=%u ok=%d blank=%d outside=%d\n", unsigned(flash.base + far), ok, blank, flash.write(flash.length, out, 1) || flash.erase(flash.length));
    Serial.println("@done");
}

void loop() { delay(1000); }
