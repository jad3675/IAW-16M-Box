// A serial byte stream as the levels a pin has to take, for sending 8N1 without a UART. The ESP32
// has three UARTs and a rev D board has four serial jobs (USB, the K line, the GPS receiver and
// the AiM output), so there the AiM packets go out through the pulse generator (RMT) instead.
#pragma once
#include <stddef.h>
#include <stdint.h>

namespace m16 {
namespace bits {

/** The pin held at [high] for [bits] bit times. */
struct Run {
    bool high;
    uint16_t bits;
};

/**
 * [n] bytes as 8N1: for each a start bit (low), eight data bits lowest first, a stop bit (high).
 * Neighbouring bits at the same level are one run. The last run is the final stop bit and
 * whatever high bits ran into it; the line must then be left high. Returns the number of runs,
 * or 0 if [cap] is too few (ten a byte always fit).
 */
inline size_t runs(const uint8_t* bytes, size_t n, Run* out, size_t cap) {
    size_t count = 0;
    auto put = [&](bool high) {
        if (count > 0 && out[count - 1].high == high) { out[count - 1].bits++; return true; }
        if (count >= cap) return false;
        out[count++] = Run{high, 1};
        return true;
    };
    for (size_t i = 0; i < n; i++) {
        if (!put(false)) return 0;
        for (int b = 0; b < 8; b++) if (!put(bytes[i] >> b & 1)) return 0;
        if (!put(true)) return 0;
    }
    return count;
}

/**
 * Where the edge after [bitsFromStart] bit times falls, in ticks of a clock of [tickHz], rounded
 * to the nearest. Taking every edge from the start keeps the rounding from adding up along a packet.
 */
constexpr uint32_t edge(uint32_t bitsFromStart, uint32_t tickHz, uint32_t baud) {
    return uint32_t((uint64_t(bitsFromStart) * tickHz + baud / 2) / baud);
}

}  // namespace bits
}  // namespace m16
