// The receiving end of the box's AiM output, standing in for a logger: takes the bytes as they
// come, finds the five-byte packets (channel, A3h, value high, value low, sum), and keeps the
// latest value of each channel with how often it arrives. The sending end is the box's m16_aim.h.
#pragma once
#include <stdint.h>

namespace rig {

class AimRx {
public:
    struct Channel {
        uint8_t id = 0;
        uint16_t value = 0;
        uint32_t count = 0, lastMs = 0;
        uint16_t minGapMs = 0xFFFF, maxGapMs = 0;
    };
    static constexpr uint8_t KNOWN[6] = {1, 17, 33, 45, 97, 105};   // rpm, water, battery, throttle, air, lambda
    Channel channel[6];
    uint32_t packets = 0, unknown = 0, skipped = 0, lastMs = 0;     // skipped: bytes that belonged to no packet

    AimRx() { clear(); }

    void clear() {
        for (uint8_t i = 0; i < 6; i++) { channel[i] = Channel(); channel[i].id = KNOWN[i]; }
        packets = unknown = skipped = lastMs = 0;
        n_ = 0;
    }

    /** One byte from the wire. True when it completed a packet, which is then in [id] and [value]. */
    bool feed(uint8_t b, uint32_t nowMs, uint8_t& id, uint16_t& value) {
        w_[n_++] = b;
        if (n_ < 5) return false;
        if (w_[1] == 0xA3 && uint8_t(w_[0] + w_[1] + w_[2] + w_[3]) == w_[4]) {
            id = w_[0];
            value = uint16_t(w_[2] << 8 | w_[3]);
            n_ = 0;
            packets++;
            lastMs = nowMs;
            Channel* c = find(id);
            if (!c) { unknown++; return true; }
            if (c->count) {
                uint32_t gap = nowMs - c->lastMs;
                uint16_t g = gap > 0xFFFF ? 0xFFFF : uint16_t(gap);
                if (g < c->minGapMs) c->minGapMs = g;
                if (g > c->maxGapMs) c->maxGapMs = g;
            }
            c->value = value;
            c->count++;
            c->lastMs = nowMs;
            return true;
        }
        // not a packet: let go of the oldest byte and try again from the next
        for (uint8_t i = 0; i < 4; i++) w_[i] = w_[i + 1];
        n_ = 4;
        skipped++;
        return false;
    }

    Channel* find(uint8_t id) {
        for (uint8_t i = 0; i < 6; i++) if (channel[i].id == id) return &channel[i];
        return nullptr;
    }

private:
    uint8_t w_[5];
    uint8_t n_ = 0;
};

}  // namespace rig
