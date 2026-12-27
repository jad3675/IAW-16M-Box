// A stand-in for a Ducati 1.6M on the diagnostic line, for testing a daughter box on a bench.
// It does what the real ECU's firmware does, as the app's SimEcu.kt has it: the announcement at
// power-on, the timed 0F AA CC handshake at 1200 baud, one-byte requests at 7812 baud answered on
// the ECU's 4.096 ms tick, and AAh test mode. On top of that it can misbehave on purpose, and it
// keeps count of everything the box says to it.
//
// Plain C++ with the clock passed in, so the desk tests run it against the box's own protocol
// engine in simulated time. The ESP32 that carries it is in src/main.cpp.
#pragma once
#include <stdint.h>
#include <stdio.h>
#include <string.h>

namespace rig {

constexpr uint32_t TICK_US = 4096;                 // the ECU's real time interrupt
constexpr uint32_t WAKE_AFTER_US = 300000;         // power-on to the first announcement byte
constexpr uint32_t WAKE_SPACING_US = 12000;
constexpr uint8_t WAKE[6] = {0x55, 0xB0, 0x80, 0x80, 0x80, 0x85};   // 55h, four key bytes, their sum

namespace code {
constexpr uint8_t REV_MSB = 0x01, REV_LSB = 0x02, INJ_MSB = 0x03, INJ_LSB = 0x04, ADVANCE = 0x05, BARO = 0x06;
constexpr uint8_t AIR = 0x07, WATER = 0x08, TPS = 0x09, BATTERY = 0x0A, TPS_TRIM = 0x0F, FGSTAT = 0x13;
constexpr uint8_t SAVED_FIRST = 0x14, SAVED_LAST = 0x16, PART_FIRST = 0x17, PART_LAST = 0x21;
constexpr uint8_t SAVED_SIGN_FIRST = 0x2E, LAST_STOCK = 0x30, LAST = 0x4F;
}
constexpr uint8_t FGSTAT_TURNING = 0x02;

enum class Speed : uint8_t { Init1200, Diag7812 };

class Ecu {
public:
    typedef void (*Say)(const char* words);

    // ------------------------------------------------------------ what it answers with
    uint8_t table[code::LAST + 1];
    uint16_t revWord = 13636, injWord = 1150;      // 1100 rpm, 2.3 ms: an engine idling
    uint8_t top = code::LAST_STOCK;                // the highest request answered. A stock chip stops at 30h.

    // ------------------------------------------------------------ misbehaving on purpose
    uint8_t dropPercent = 0;       // this share of requests gets no answer
    bool mute = false;             // no request gets an answer, as an ECU that has lost power
    bool noise = false;            // every byte is answered with FFh, as a dead line reads
    bool testsFail = false;        // tests end with EEh
    uint16_t testPercent = 100;    // how long the tests take, as a share of the real thing
    bool tear = false;             // change the engine speed between its two halves being read
    uint16_t tearA = 5000, tearB = 3750, tearEvery = 5;   // 3000 and 4000 rpm; every fifth sample

    // ------------------------------------------------------------ what it has seen
    struct Seen {
        uint32_t wakes = 0, handshakes = 0, handshakesBad = 0;
        uint16_t gap1Ms = 0, gap2Ms = 0;           // between the handshake bytes, as last measured
        uint32_t requests = 0, dropped = 0, beyond = 0;      // beyond: asked above [top], no answer given
        uint32_t forbidden = 0, strange = 0;       // 8Eh or 8Fh; anything else an ECU has no use for
        uint8_t lastStrange = 0;
        uint32_t periodN = 0, periodMaxUs = 0;
        uint64_t periodSumUs = 0;
        uint32_t testModes = 0, tests = 0, testsCancelled = 0, aaIgnored = 0, tears = 0, noiseBytes = 0;
        uint8_t testList[8] = {0, 0, 0, 0, 0, 0, 0, 0};      // the last eight tests started
    } seen;

    explicit Ecu(Say say = nullptr) : say_(say) {
        memset(table, 0, sizeof table);
        table[code::ADVANCE] = 16;                 // 8 degrees
        table[code::BARO] = 234;                   // 760 mmHg
        table[code::AIR] = 23 + 55;
        table[code::WATER] = 80 + 55;
        table[code::TPS] = 8;                      // on the idle stop
        table[code::BATTERY] = 222;                // 13.9 V
        table[code::TPS_TRIM] = 0x80;
        table[code::FGSTAT] = 0x02 | 0x04 | 0x08;
        const char* part = "16M.B9 RIG ";
        for (uint8_t i = 0; i <= code::PART_LAST - code::PART_FIRST; i++) table[code::PART_FIRST + i] = uint8_t(part[i]);
    }

    bool powered() const { return powered_; }
    bool inDiag() const { return inDiag_; }
    bool inTestMode() const { return testMode_; }
    /** 0 before the handshake's first byte, 1 after it, 2 after the second. */
    uint8_t handshakeStep() const { return inDiag_ ? 0 : idx_; }
    uint8_t runningTest() const { return testCode_; }
    /** The speed the ECU is listening and sending at. The line has to be set to match. */
    Speed speed() const { return noise || inDiag_ ? Speed::Diag7812 : Speed::Init1200; }

    void powerOn(uint64_t now) {
        powerOff();
        powered_ = true;
        bootUs_ = now;
        for (uint8_t i = 0; i < sizeof WAKE; i++) push(now + WAKE_AFTER_US + uint64_t(i) * WAKE_SPACING_US, WAKE[i], true);
        tell("key on");
    }

    void powerOff() {
        if (powered_) tell("key off");
        powered_ = inDiag_ = testMode_ = false;
        idx_ = 0;
        testCode_ = 0;
        head_ = count_ = 0;
        lastCode_ = 0;
        revPhase_ = 0;
        lastReqUs_ = 0;
    }

    /** A byte the box sent, at the moment its last bit arrived. Never the rig's own echo. */
    void heard(uint8_t b, uint64_t now) {
        if (!powered_) return;
        if (noise) {
            seen.noiseBytes++;
            push(now + 2000, 0xFF);
            return;
        }
        if (!inDiag_) { handshake(b, now); return; }
        if (b == 0x8E || b == 0x8F) {
            seen.forbidden++;
            char w[40];
            snprintf(w, sizeof w, "FORBIDDEN %02X on the line", b);
            tell(w);
            return;
        }
        if (testMode_) {
            if (b == 0xFF) {
                if (testCode_ != 0) { testCancelled_ = true; testEndsUs_ = now; seen.testsCancelled++; }
                else { reply(0xFF, now); testMode_ = false; tell("test mode left"); }
                return;
            }
            if (testCode_ == 0 && b >= 0x80 && b <= 0x87) {
                reply(b, now);
                testCode_ = b;
                testCancelled_ = false;
                testEndsUs_ = now + uint64_t(durationMs(b)) * 1000 * testPercent / 100;
                seen.tests++;
                memmove(seen.testList, seen.testList + 1, sizeof seen.testList - 1);
                seen.testList[sizeof seen.testList - 1] = b;
                char w[24];
                snprintf(w, sizeof w, "test %02X started", b);
                tell(w);
                return;
            }
        } else if (b == 0xAA) {
            if (table[code::FGSTAT] & FGSTAT_TURNING) { seen.aaIgnored++; return; }   // the firmware ignores it with the engine turning
            reply(0xAA, now);
            testMode_ = true;
            testCode_ = 0;
            seen.testModes++;
            tell("test mode entered");
            return;
        }
        if (b >= 1 && b <= code::LAST) { request(b, now); return; }
        seen.strange++;
        seen.lastStrange = b;
    }

    /** Call often. Ends a running test when its time is up. */
    void tick(uint64_t now) {
        if (!testMode_ || testCode_ == 0 || now < testEndsUs_) return;
        if (testCode_ == 0x84 && !testCancelled_) {                  // "clear stored faults" clears them
            for (uint8_t c = code::SAVED_FIRST; c <= code::SAVED_LAST; c++) table[c] = 0;
            for (uint8_t c = code::SAVED_SIGN_FIRST; c <= code::LAST_STOCK; c++) table[c] = 0;
        }
        char w[32];
        snprintf(w, sizeof w, "test %02X %s", testCode_, testCancelled_ ? "cancelled" : testsFail ? "failed" : "passed");
        tell(w);
        testCode_ = 0;
        push(now + 1000, testsFail && !testCancelled_ ? 0xEE : 0xFF);
    }

    /** When the next byte is due to be sent, or 0 for nothing waiting. */
    uint64_t nextAt() const { return count_ ? q_[head_].at : 0; }

    /** A byte whose time has come. [wake] is set for the announcement, which goes at 1200 baud whatever. */
    bool due(uint64_t now, uint8_t& b, bool* wake = nullptr) {
        if (count_ == 0 || q_[head_].at > now) return false;
        b = q_[head_].byte;
        if (wake) *wake = q_[head_].wake;
        if (q_[head_].wake && b == WAKE[0]) seen.wakes++;
        head_ = uint8_t((head_ + 1) % CAP);
        count_--;
        return true;
    }

    uint8_t value(uint8_t c) const {
        switch (c) {
            case code::REV_MSB: return uint8_t(revWord >> 8);
            case code::REV_LSB: return uint8_t(revWord);
            case code::INJ_MSB: return uint8_t(injWord >> 8);
            case code::INJ_LSB: return uint8_t(injWord);
            default: return c <= code::LAST ? table[c] : 0;
        }
    }

    static uint32_t durationMs(uint8_t test) {
        switch (test) {
            case 0x80: return 30700;                       // fuel pump
            case 0x81: case 0x82: case 0x83: case 0x87: return 5000;
            case 0x84: return 150;
            case 0x86: return 2000;
            default: return 10;
        }
    }

    void clearSeen() { seen = Seen(); }

private:
    struct Out { uint64_t at; uint8_t byte; bool wake; };
    static constexpr uint8_t CAP = 16;
    Out q_[CAP];
    uint8_t head_ = 0, count_ = 0;
    Say say_;
    bool powered_ = false, inDiag_ = false, testMode_ = false, testCancelled_ = false;
    uint8_t idx_ = 0, testCode_ = 0, lastCode_ = 0, revPhase_ = 0;
    uint16_t tearCount_ = 0;
    uint64_t bootUs_ = 0, lastByteUs_ = 0, testEndsUs_ = 0, lastReqUs_ = 0;
    uint32_t rng_ = 0x16D0C0DE;

    void tell(const char* words) { if (say_) say_(words); }

    void push(uint64_t at, uint8_t b, bool wake = false) {
        if (count_ == CAP) return;
        q_[(head_ + count_) % CAP] = {at, b, wake};
        count_++;
    }

    /** The reply leaves on the first tick after the request is in. */
    void reply(uint8_t b, uint64_t now) {
        push(bootUs_ + ((now - bootUs_) / TICK_US + 1) * TICK_US, b);
    }

    uint32_t random() { rng_ = rng_ * 1664525u + 1013904223u; return rng_ >> 8; }

    void handshake(uint8_t b, uint64_t now) {
        uint32_t gapMs = uint32_t((now - lastByteUs_ + 500) / 1000);
        bool inTime = gapMs >= 85 && gapMs <= 131;
        if (idx_ == 0) {
            if (b == 0x0F) { idx_ = 1; lastByteUs_ = now; }
            return;
        }
        if (idx_ == 1) {
            seen.gap1Ms = uint16_t(gapMs > 65535 ? 65535 : gapMs);
            if (b == 0xAA && inTime) { idx_ = 2; lastByteUs_ = now; return; }
            idx_ = b == 0x0F ? 1 : 0;
            if (idx_) lastByteUs_ = now;
            fail(1, b, gapMs);
            return;
        }
        idx_ = 0;
        seen.gap2Ms = uint16_t(gapMs > 65535 ? 65535 : gapMs);
        if (b == 0xCC && inTime) {
            inDiag_ = true;
            seen.handshakes++;
            lastCode_ = 0;
            revPhase_ = 0;
            char w[48];
            snprintf(w, sizeof w, "handshake good, gaps %u and %u ms", seen.gap1Ms, seen.gap2Ms);
            tell(w);
            return;
        }
        fail(2, b, gapMs);
    }

    void fail(int which, uint8_t b, uint32_t gapMs) {
        seen.handshakesBad++;
        char w[64];
        snprintf(w, sizeof w, "handshake refused at byte %d: %02X after %u ms", which + 1, b, unsigned(gapMs));
        tell(w);
    }

    void request(uint8_t c, uint64_t now) {
        seen.requests++;
        if (lastReqUs_ != 0 && now - lastReqUs_ < 50000) {
            uint32_t period = uint32_t(now - lastReqUs_);
            seen.periodSumUs += period;
            seen.periodN++;
            if (period > seen.periodMaxUs) seen.periodMaxUs = period;
        }
        lastReqUs_ = now;
        uint8_t was = lastCode_;
        lastCode_ = c;
        if (c > top) { seen.beyond++; return; }
        if (mute) return;
        if (dropPercent && random() % 100 < dropPercent) { seen.dropped++; return; }
        reply(value(c), now);
        // The box reads the high half, the low half, and the high half again. Changing the word
        // after the low half has gone out is the one moment that would leave it holding the old
        // low half with the new high half, if it did not look twice.
        if (c == code::REV_MSB) revPhase_ = (was != code::REV_MSB && was != code::REV_LSB) ? 1 : 0;
        else if (c == code::REV_LSB && revPhase_ == 1) {
            revPhase_ = 0;
            if (tear && ++tearCount_ >= tearEvery) {
                tearCount_ = 0;
                revWord = revWord == tearA ? tearB : tearA;
                seen.tears++;
            }
        } else revPhase_ = 0;
    }
};

}  // namespace rig
