// The flash beyond the first 4 MB of a 16 MB module, as somewhere to keep rides.
//
// Both boards run the same image with the same 4 MB partition table, so nothing in that table
// can describe this space. The firmware asks the chip itself how big it is, and anything past
// 4 MB is the ride log's. On a 4 MB module (rev B) there is nothing past it and no log.
#pragma once
#include <stdint.h>
#include "esp_flash.h"
#include "esp_flash_chips/esp_flash_types.h"
#include "m16_ride.h"

struct LogFlash : m16::ride::Flash {
    static constexpr uint32_t FIRST = 4u * 1024 * 1024;      // where the partition table's world ends
    uint32_t physical = 0, base = 0, length = 0;

    /** Finds the space. False, and length 0, if the module has none. */
    bool begin() {
        length = 0;
        if (esp_flash_get_physical_size(nullptr, &physical) != ESP_OK) { physical = 0; return false; }
        if (physical < FIRST + 4 * SECTOR) return false;
        // The driver goes by the size written in the image's header, which says 4 MB so that the
        // image suits both modules, and refuses addresses past it. Tell it what the chip said.
        if (esp_flash_default_chip && esp_flash_default_chip->size < physical) esp_flash_default_chip->size = physical;
        base = FIRST;
        length = (physical - FIRST) / SECTOR * SECTOR;
        return true;
    }
    uint32_t size() override { return length; }
    bool read(uint32_t at, uint8_t* out, uint32_t n) override {
        return at + n <= length && esp_flash_read(nullptr, out, base + at, n) == ESP_OK;
    }
    bool write(uint32_t at, const uint8_t* in, uint32_t n) override {
        return at + n <= length && esp_flash_write(nullptr, in, base + at, n) == ESP_OK;
    }
    bool erase(uint32_t at) override {
        return at % SECTOR == 0 && at + SECTOR <= length && esp_flash_erase_region(nullptr, base + at, SECTOR) == ESP_OK;
    }
};
