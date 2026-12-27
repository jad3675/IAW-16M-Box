// Everything the rig does that is not an ESP32 pin: the ECU, the logger, watching the line, and
// the commands that drive it all. The ESP32's side of it is src/main.cpp. host/rig_desk.cpp puts
// the same code on a desk with the box's own protocol engine on the other end of a pretend wire,
// so the control program can be tried from end to end with no hardware.
//
// The commands are lines beginning with @, and so is each answer:
//
//   @id                      who this is, and how its breadboard is said to be wired
//   @wire k=npn|chip aim=direct|chip      how it is wired; kept, then the rig restarts
//   @key on|off|auto         the ECU's power. auto: on whenever the box's line is up
//   @v 05=20 08=8C           what to answer a request with: code=value, both hex
//   @w rev=13636 inj=1150 top=48          the two 16-bit values, and the highest request answered
//   @fault drop=2 mute=1 noise=1 tear=1 a=5000 b=3750 every=5 testsfail=1 testpercent=10 | none
//   @dac 1=120 2=60          the two wideband outputs, 0 to 255
//   @ecu                     what the ECU end has seen
//   @aim                     what the logger end has read
//   @feed on|off             every AiM packet as it arrives: "@p channel value ms"
//   @raw on|off              every byte from the AiM terminal as it arrives, packet or not: "@r ms 01A30BB867..."
//   @clear                   every count back to zero
//   @line up|pin             take K as powered whatever the pin says (for a pretend board), or go by the pin
//   @lines                   the three input pins as they are now
//
// Things that happen are reported unasked as "@ev ms words".
#pragma once
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "rig_aim.h"
#include "rig_ecu.h"

namespace rig {

constexpr int VERSION_MAJOR = 1, VERSION_MINOR = 1;

/** What the rest needs of the board it is on. */
struct Board {
    virtual void print(const char* line) = 0;                  // one line to the control program, no line ending
    virtual void dac(uint8_t channel, uint8_t code) = 0;       // channel 0 or 1
    virtual void mac(uint8_t out[6]) = 0;
    virtual void pins(int& k, int& l, int& aim) = 0;           // the input pins' levels
    virtual uint32_t lEdges() = 0;                             // falling edges on L since power-on
    virtual uint32_t millis() = 0;
    /** Keep how the breadboard is wired and start again with it. Does not return on the ESP32. */
    virtual void rewire(bool kThroughChip, bool aimThroughChip) = 0;
    virtual ~Board() {}
};

class Core {
public:
    Ecu ecu;
    AimRx aim;
    bool kThroughChip = false, aimThroughChip = false;   // as the board was started
    bool keyAuto = false, feed = false, raw = false, lineUp = false, lineForced = false;
    uint32_t framing = 0;

    explicit Core(Board& board) : ecu(&Core::said), board_(board) { self_ = this; }

    // ------------------------------------------------------------- the line

    /** Call often with the level of the K receive pin. */
    void watchLine(bool high, uint64_t now) {
        if (high || lineForced) {
            lowSinceUs_ = 0;
            if (highSinceUs_ == 0) highSinceUs_ = now;
            if (!lineUp && now - highSinceUs_ > 20000) {
                lineUp = true;
                event("line up");
                if (keyAuto) ecu.powerOn(now);
            }
        } else {
            highSinceUs_ = 0;
            if (lowSinceUs_ == 0) lowSinceUs_ = now;
            // The longest a byte holds the line low is 7.5 ms. This long means the box is off, or holding it.
            if (lineUp && now - lowSinceUs_ > 100000) {
                lineUp = false;
                event("line down");
                if (keyAuto) ecu.powerOff();
            }
        }
    }

    /** A byte the rig is about to put on K: it will come back, and must not be taken for the box's. */
    void sending(uint8_t b, uint64_t now, uint32_t byteUs) {
        if (echoCount_ == 8) return;
        echoes_[(echoHead_ + echoCount_) % 8] = {b, now + 3 * uint64_t(byteUs) + 4000};
        echoCount_++;
    }

    /** A byte off K. */
    void heard(uint8_t b, uint64_t now) {
        while (echoCount_ && echoes_[echoHead_].until < now) {          // one of ours never came back
            echoHead_ = uint8_t((echoHead_ + 1) % 8);
            echoCount_--;
            echoMissing_++;
        }
        if (echoCount_ && echoes_[echoHead_].byte == b) {
            echoHead_ = uint8_t((echoHead_ + 1) % 8);
            echoCount_--;
            echoGood_++;
            return;
        }
        ecu.heard(b, now);
    }

    /** Call every time round, after any byte has been taken in. */
    void tick(uint64_t now) {
        ecu.tick(now);
        // The box sends its handshake on L as well as K. From the first byte being in to the third,
        // AAh and CCh go by: six falling edges on a working L wire.
        uint8_t step = ecu.handshakeStep();
        if (step == 1 && lastStep_ != 1) lEdgesAtStart_ = board_.lEdges();
        lastStep_ = step;
        if (ecu.seen.handshakes != lastHandshakes_) {
            lastHandshakes_ = ecu.seen.handshakes;
            lEdgesInHandshake_ = board_.lEdges() - lEdgesAtStart_;
        }
        if (rawN_ && board_.millis() - rawSinceMs_ >= 25) flushRaw();
    }

    /** A byte from the box's AiM terminal. */
    void aimByte(uint8_t b) {
        uint8_t id;
        uint16_t value;
        uint32_t ms = board_.millis();
        if (raw) {
            if (rawN_ == 0) rawSinceMs_ = ms;
            rawBytes_[rawN_++] = b;
            if (rawN_ == sizeof rawBytes_) flushRaw();
        }
        if (aim.feed(b, ms, id, value) && feed) {
            char line[40];
            snprintf(line, sizeof line, "@p %u %u %u", id, value, unsigned(ms));
            board_.print(line);
        }
    }

    // ------------------------------------------------------------- commands

    void command(char* s, uint64_t now) {
        char out[640];
        if (!strcmp(s, "@id")) {
            uint8_t m[6];
            board_.mac(m);
            snprintf(out, sizeof out, "@id rig=%d.%d mac=%02X%02X%02X%02X%02X%02X k=%s aim=%s", VERSION_MAJOR, VERSION_MINOR,
                     m[0], m[1], m[2], m[3], m[4], m[5], kThroughChip ? "chip" : "npn", aimThroughChip ? "chip" : "direct");
        } else if (!strncmp(s, "@wire", 5)) {
            bool k = strstr(s, "k=chip") ? true : strstr(s, "k=npn") ? false : kThroughChip;
            bool a = strstr(s, "aim=chip") ? true : strstr(s, "aim=direct") ? false : aimThroughChip;
            snprintf(out, sizeof out, "@wire k=%s aim=%s", k ? "chip" : "npn", a ? "chip" : "direct");
            board_.print(out);
            board_.rewire(k, a);
            kThroughChip = k;
            aimThroughChip = a;
            return;
        } else if (!strcmp(s, "@key on")) {
            keyAuto = false;
            ecu.powerOn(now);
            snprintf(out, sizeof out, "@key on");
        } else if (!strcmp(s, "@key off")) {
            keyAuto = false;
            ecu.powerOff();
            snprintf(out, sizeof out, "@key off");
        } else if (!strcmp(s, "@key auto")) {
            keyAuto = true;
            if (lineUp && !ecu.powered()) ecu.powerOn(now);
            if (!lineUp) ecu.powerOff();
            snprintf(out, sizeof out, "@key auto");
        } else if (!strncmp(s, "@v ", 3)) {
            int count = 0;
            for (char* p = strtok(s + 3, " "); p; p = strtok(nullptr, " ")) {
                char* eq = strchr(p, '=');
                if (!eq) continue;
                long c = strtol(p, nullptr, 16), v = strtol(eq + 1, nullptr, 16);
                if (c >= 1 && c <= code::LAST && v >= 0 && v <= 255) { ecu.table[c] = uint8_t(v); count++; }
            }
            snprintf(out, sizeof out, "@v set=%d", count);
        } else if (!strncmp(s, "@w ", 3)) {
            ecu.revWord = uint16_t(field(s, "rev", ecu.revWord));
            ecu.injWord = uint16_t(field(s, "inj", ecu.injWord));
            ecu.top = uint8_t(field(s, "top", ecu.top));
            snprintf(out, sizeof out, "@w rev=%u inj=%u top=%u", ecu.revWord, ecu.injWord, ecu.top);
        } else if (!strncmp(s, "@fault", 6)) {
            if (strstr(s, "none")) { ecu.dropPercent = 0; ecu.mute = ecu.noise = ecu.testsFail = ecu.tear = false; ecu.testPercent = 100; }
            ecu.dropPercent = uint8_t(field(s, "drop", ecu.dropPercent));
            ecu.mute = field(s, "mute", ecu.mute) != 0;
            ecu.noise = field(s, "noise", ecu.noise) != 0;
            ecu.testsFail = field(s, "testsfail", ecu.testsFail) != 0;
            ecu.testPercent = uint16_t(field(s, "testpercent", ecu.testPercent));
            ecu.tear = field(s, "tear", ecu.tear) != 0;
            ecu.tearA = uint16_t(field(s, "a", ecu.tearA));
            ecu.tearB = uint16_t(field(s, "b", ecu.tearB));
            ecu.tearEvery = uint16_t(field(s, "every", ecu.tearEvery));
            if (ecu.tear && ecu.revWord != ecu.tearA && ecu.revWord != ecu.tearB) ecu.revWord = ecu.tearA;
            snprintf(out, sizeof out, "@fault drop=%u mute=%d noise=%d testsfail=%d testpercent=%u tear=%d a=%u b=%u every=%u", ecu.dropPercent,
                     ecu.mute, ecu.noise, ecu.testsFail, ecu.testPercent, ecu.tear, ecu.tearA, ecu.tearB, ecu.tearEvery);
        } else if (!strncmp(s, "@dac", 4)) {
            for (uint8_t ch = 0; ch < 2; ch++) {
                dac_[ch] = uint8_t(field(s, ch ? "2" : "1", dac_[ch]));
                board_.dac(ch, dac_[ch]);
            }
            snprintf(out, sizeof out, "@dac 1=%u 2=%u", dac_[0], dac_[1]);
        } else if (!strcmp(s, "@ecu")) {
            const Ecu::Seen& n = ecu.seen;
            snprintf(out, sizeof out,
                     "@ecu key=%d auto=%d diag=%d line=%d speed=%d wakes=%u hs=%u hsbad=%u g1=%u g2=%u ledges=%u req=%u period=%u periodmax=%u "
                     "dropped=%u beyond=%u forbidden=%u strange=%u last=%02X testmode=%d test=%02X testmodes=%u tests=%u cancelled=%u aaignored=%u "
                     "tears=%u noise=%u echo=%u noecho=%u framing=%u rev=%u list=%02X%02X%02X%02X%02X%02X%02X%02X",
                     ecu.powered(), keyAuto, ecu.inDiag(), lineUp, ecu.speed() == Speed::Init1200 ? 1200 : 7812,
                     unsigned(n.wakes), unsigned(n.handshakes), unsigned(n.handshakesBad), n.gap1Ms, n.gap2Ms, unsigned(lEdgesInHandshake_),
                     unsigned(n.requests), unsigned(n.periodN ? n.periodSumUs / n.periodN : 0), unsigned(n.periodMaxUs),
                     unsigned(n.dropped), unsigned(n.beyond), unsigned(n.forbidden), unsigned(n.strange), n.lastStrange,
                     ecu.inTestMode(), ecu.runningTest(), unsigned(n.testModes), unsigned(n.tests), unsigned(n.testsCancelled),
                     unsigned(n.aaIgnored), unsigned(n.tears), unsigned(n.noiseBytes), unsigned(echoGood_), unsigned(echoMissing_),
                     unsigned(framing), ecu.revWord,
                     n.testList[0], n.testList[1], n.testList[2], n.testList[3], n.testList[4], n.testList[5], n.testList[6], n.testList[7]);
        } else if (!strcmp(s, "@aim")) {
            uint32_t ms = board_.millis();
            int at = snprintf(out, sizeof out, "@aim packets=%u unknown=%u skipped=%u age=%d", unsigned(aim.packets), unsigned(aim.unknown),
                              unsigned(aim.skipped), aim.packets ? int(ms - aim.lastMs) : -1);
            for (const AimRx::Channel& c : aim.channel)
                at += snprintf(out + at, sizeof out - size_t(at), " c%u=%u/%u/%u/%u/%d", c.id, c.value, unsigned(c.count),
                               c.count > 1 ? c.minGapMs : 0, c.maxGapMs, c.count ? int(ms - c.lastMs) : -1);
        } else if (!strcmp(s, "@clear")) {
            ecu.clearSeen();
            aim.clear();
            echoGood_ = echoMissing_ = framing = 0;
            lEdgesInHandshake_ = 0;
            lastHandshakes_ = 0;
            snprintf(out, sizeof out, "@clear ok");
        } else if (!strcmp(s, "@feed on") || !strcmp(s, "@feed off")) {
            feed = s[7] == 'n';
            snprintf(out, sizeof out, "@feed %s", feed ? "on" : "off");
        } else if (!strcmp(s, "@raw on") || !strcmp(s, "@raw off")) {
            raw = s[6] == 'n';
            rawN_ = 0;
            snprintf(out, sizeof out, "@raw %s", raw ? "on" : "off");
        } else if (!strcmp(s, "@line pin") || !strcmp(s, "@line up")) {
            lineForced = s[6] == 'u';
            snprintf(out, sizeof out, "@line %s", lineForced ? "up" : "pin");
        } else if (!strcmp(s, "@lines")) {
            int k, l, a;
            board_.pins(k, l, a);
            snprintf(out, sizeof out, "@lines k=%d l=%d aim=%d ledges=%u", k, l, a, unsigned(board_.lEdges()));
        } else {
            snprintf(out, sizeof out, "@error unknown");
        }
        board_.print(out);
    }

    /** Takes characters as they come and runs each finished line. */
    void typed(char c, uint64_t now) {
        if (c == '\r') return;
        if (c == '\n') {
            line_[n_] = 0;
            if (line_[0] == '@') command(line_, now);
            n_ = 0;
        } else if (n_ + 1 < sizeof line_) line_[n_++] = c;
    }

    void event(const char* words) {
        char out[96];
        snprintf(out, sizeof out, "@ev %u %s", unsigned(board_.millis()), words);
        board_.print(out);
    }

private:
    /** What has come from the AiM terminal since the last line, as hex, stamped with when the first of it arrived. */
    void flushRaw() {
        static const char D[] = "0123456789ABCDEF";
        char out[24 + 2 * sizeof rawBytes_];
        int at = snprintf(out, sizeof out, "@r %u ", unsigned(rawSinceMs_));
        for (uint8_t i = 0; i < rawN_; i++) { out[at++] = D[rawBytes_[i] >> 4]; out[at++] = D[rawBytes_[i] & 15]; }
        out[at] = 0;
        rawN_ = 0;
        board_.print(out);
    }

    uint8_t rawBytes_[20];
    uint8_t rawN_ = 0;
    uint32_t rawSinceMs_ = 0;

    struct Echo { uint8_t byte; uint64_t until; };
    Board& board_;
    Echo echoes_[8];
    uint8_t echoHead_ = 0, echoCount_ = 0;
    uint32_t echoGood_ = 0, echoMissing_ = 0;
    uint64_t lowSinceUs_ = 0, highSinceUs_ = 0;
    uint32_t lEdgesAtStart_ = 0, lEdgesInHandshake_ = 0, lastHandshakes_ = 0;
    uint8_t lastStep_ = 0;
    uint8_t dac_[2] = {0, 0};
    char line_[160];
    size_t n_ = 0;

    // The ECU reports through a plain function. There is one rig to a program.
    static inline Core* self_ = nullptr;
    static void said(const char* words) { if (self_) self_->event(words); }

    /** "name=value" in a command, or [fallback]. A leading 0x makes it hex. */
    static long field(const char* s, const char* name, long fallback) {
        size_t n = strlen(name);
        for (const char* p = s; (p = strstr(p, name)) != nullptr; p += n)
            if ((p == s || p[-1] == ' ') && p[n] == '=') return strtol(p + n + 1, nullptr, 0);
        return fallback;
    }
};

}  // namespace rig
