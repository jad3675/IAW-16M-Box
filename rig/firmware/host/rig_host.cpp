// The rig's ECU and AiM decoder checked on a desk against the box's own protocol engine, in
// simulated time: the same m16_box.cpp the box runs, wired to the same rig_ecu.h the rig runs.
//
// Build: c++ -std=c++17 -O2 -Wall -I lib/rig -I ../../firmware/lib/m16box host/rig_host.cpp ../../firmware/lib/m16box/m16_box.cpp -o rig-host
#include <cstdio>
#include <cstring>
#include <deque>
#include <set>
#include <string>
#include <vector>

#include "m16_aim.h"
#include "m16_box.h"
#include "rig_aim.h"
#include "rig_ecu.h"

using namespace m16;

namespace {

int failures = 0;
#define CHECK(cond, ...) do { if (!(cond)) { failures++; std::printf("FAIL %s:%d: ", __FILE__, __LINE__); std::printf(__VA_ARGS__); std::printf("\n"); } } while (0)

std::vector<std::string> said;
void note(const char* words) { said.push_back(words); }

/** One wire between the box's engine and the rig's ECU. Every byte either end sends is heard by both. */
struct Wire : Port {
    struct Rx { uint64_t at; uint8_t byte; };
    uint64_t now = 1000;
    std::deque<Rx> rx;                 // on their way to the box
    Baud boxBaud = Baud::Init1200;
    rig::Ecu ecu{note};
    std::vector<uint8_t> boxSent;
    int notAllowed = 0;

    static uint32_t byteUs(bool slow) { return slow ? 8333 : 1280; }
    bool ecuSlow() const { return ecu.speed() == rig::Speed::Init1200; }

    /** Moves the ECU's due bytes onto the wire. */
    void pump() {
        ecu.tick(now);
        uint8_t b;
        bool wake;
        while (ecu.due(now, b, &wake)) {
            bool slow = wake || ecuSlow();
            if (slow == (boxBaud == Baud::Init1200)) rx.push_back({now + byteUs(slow), b});   // else the box hears rubbish, which it drops
        }
    }
    void advance(uint64_t to) {
        while (now < to) {
            uint64_t step = to;
            uint64_t next = ecu.nextAt();
            if (next > now && next < step) step = next;
            if (step > now + 1000) step = now + 1000;      // so tests in progress end on time
            now = step;
            pump();
        }
    }
    void setBaud(Baud b) override { boxBaud = b; }
    void write(uint8_t b) override {
        boxSent.push_back(b);
        if (b == 0x8E || b == 0x8F) notAllowed++;
        bool slow = boxBaud == Baud::Init1200;
        rx.push_back({now + byteUs(slow), b});             // the box's own echo
        if (slow == ecuSlow()) ecu.heard(b, now + byteUs(slow));
    }
    int read(uint32_t timeoutUs) override {
        uint64_t until = now + timeoutUs;
        for (;;) {
            pump();
            size_t best = rx.size();
            for (size_t i = 0; i < rx.size(); i++) if (best == rx.size() || rx[i].at < rx[best].at) best = i;
            if (best != rx.size() && rx[best].at <= until) {
                if (rx[best].at > now) advance(rx[best].at);
                // the queue may have grown while time moved on
                best = 0;
                for (size_t i = 1; i < rx.size(); i++) if (rx[i].at < rx[best].at) best = i;
                uint8_t b = rx[best].byte;
                rx.erase(rx.begin() + long(best));
                return b;
            }
            uint64_t next = ecu.nextAt();
            if (next != 0 && next <= until) { advance(next > now ? next : now + 1); continue; }
            if (ecu.runningTest() != 0 && now < until) { advance(now + 1000 < until ? now + 1000 : until); continue; }
            advance(until);
            return -1;
        }
    }
    void purge() override {
        for (size_t i = 0; i < rx.size();) { if (rx[i].at <= now) rx.erase(rx.begin() + long(i)); else i++; }
    }
    uint64_t micros() override { advance(now + 20); return now; }
    void sleepMs(uint32_t ms) override { advance(now + uint64_t(ms) * 1000); }
};

/** The phone's place: keeps the latest snapshot, and can ask for a test. */
struct Listener : Link {
    Snapshot last;
    int samples = 0, testsPassed = 0, testsFailed = 0;
    uint8_t ask = 0;
    void send(const uint8_t* f, uint8_t) override {
        if (f[0] == frame::SAMPLE) samples++;
        if (f[0] == frame::TEST && f[2] == uint8_t(TestPhase::Passed)) testsPassed++;
        if (f[0] == frame::TEST && f[2] == uint8_t(TestPhase::Failed)) testsFailed++;
    }
    uint8_t poll(uint8_t* f, uint8_t) override {
        if (!ask) return 0;
        f[0] = frame::RUN_TEST; f[1] = ask;
        ask = 0;
        return 2;
    }
    void latest(const Snapshot& s) override { last = s; }
};

struct Bench {
    Wire wire;
    Listener phone;
    Box box{wire, phone, Box::BootKind::PowerOn, 0, 9};
    void run(uint32_t ms) {
        uint64_t until = wire.now + uint64_t(ms) * 1000;
        while (wire.now < until) box.step();
    }
    /** One second of the box's AiM output for what it holds now, through the rig's decoder. */
    rig::AimRx logger() {
        rig::AimRx rx;
        uint8_t pk[5], id;
        uint16_t value;
        for (uint8_t t = 0; t < 100; t++)
            if (aim::tick(t, phone.last, pk)) for (uint8_t b : pk) rx.feed(b, t * 10u, id, value);
        return rx;
    }
};

void connects() {
    Bench b;
    b.wire.ecu.powerOn(b.wire.now);
    b.run(4000);
    const rig::Ecu::Seen& n = b.wire.ecu.seen;
    CHECK(b.box.connected(), "the box did not find the rig's ECU (state %d)", int(b.box.state()));
    CHECK(n.wakes == 1 && n.handshakes == 1 && n.handshakesBad == 0, "wakes %u, handshakes %u good %u bad", n.wakes, n.handshakes, n.handshakesBad);
    CHECK(n.gap1Ms >= 100 && n.gap1Ms <= 116 && n.gap2Ms >= 100 && n.gap2Ms <= 116, "handshake gaps %u and %u ms", n.gap1Ms, n.gap2Ms);
    CHECK(n.requests > 300, "only %u requests in four seconds", n.requests);
    CHECK(n.forbidden == 0 && n.strange == 0 && n.beyond == 0, "forbidden %u, strange %u, beyond %u", n.forbidden, n.strange, n.beyond);
    uint32_t mean = n.periodN ? uint32_t(n.periodSumUs / n.periodN) : 0;
    CHECK(mean > 3900 && mean < 4300, "requests %u us apart on average, not one ECU tick", mean);
    CHECK(b.wire.notAllowed == 0, "8E or 8F went out");

    // what went in comes out of the AiM stream
    rig::AimRx rx = b.logger();
    CHECK(rx.skipped == 0 && rx.unknown == 0 && rx.packets == 10 + 10 + 5 + 2 + 2, "AiM: %u packets, %u skipped, %u unknown", rx.packets, rx.skipped, rx.unknown);
    CHECK(rx.find(1)->value == 15000000u / 13636, "rpm %u", rx.find(1)->value);
    CHECK(rx.find(33)->value == 222 * 125 / 2 / 10, "battery %u", rx.find(33)->value);
    CHECK(rx.find(17)->value == (80 + 100) * 10 && rx.find(97)->value == (23 + 100) * 10, "water %u, air %u", rx.find(17)->value, rx.find(97)->value);
    CHECK(rx.find(1)->minGapMs == 100 && rx.find(1)->maxGapMs == 100 && rx.find(33)->minGapMs == 200 && rx.find(17)->minGapMs == 500, "AiM rates");
    CHECK(rx.find(105)->count == 0, "lambda sent with no wideband");

    // new values arrive
    b.wire.ecu.revWord = 1500;                       // 10000 rpm
    b.wire.ecu.table[rig::code::TPS] = 200;
    b.wire.ecu.table[rig::code::WATER] = 55 + 95;
    b.run(1500);
    rx = b.logger();
    CHECK(rx.find(1)->value == 10000 && rx.find(17)->value == 1950, "after a change: rpm %u, water %u", rx.find(1)->value, rx.find(17)->value);
    CHECK(rx.find(45)->value == scale::throttleTenthsDeg(200), "throttle %u", rx.find(45)->value);
}

void losesAndFinds() {
    Bench b;
    b.wire.ecu.powerOn(b.wire.now);
    b.run(3000);
    CHECK(b.box.connected(), "no connection to begin with");
    b.wire.ecu.mute = true;
    b.run(3000);
    CHECK(!b.box.connected(), "the box still thinks a silent ECU is there");
    b.wire.ecu.mute = false;
    b.run(6000);
    CHECK(b.box.connected(), "the box did not find the ECU again once it answered");
    CHECK(b.wire.ecu.seen.handshakes == 1, "the ECU was still in diagnostic mode, yet took %u handshakes", b.wire.ecu.seen.handshakes);

    b.wire.ecu.powerOff();                           // key off and on: the handshake again
    b.run(3000);
    CHECK(!b.box.connected(), "the box still thinks an unpowered ECU is there");
    b.wire.ecu.powerOn(b.wire.now);
    b.run(9000);
    CHECK(b.box.connected() && b.wire.ecu.seen.handshakes == 2, "after key off and on: connected %d, handshakes %u", b.box.connected(), b.wire.ecu.seen.handshakes);
}

void survivesDrops() {
    Bench b;
    b.wire.ecu.powerOn(b.wire.now);
    b.run(3000);
    b.wire.ecu.dropPercent = 2;
    int before = b.phone.samples;
    b.run(10000);
    CHECK(b.wire.ecu.seen.dropped > 20, "only %u requests dropped", b.wire.ecu.seen.dropped);
    CHECK(b.box.connected() && b.wire.ecu.seen.handshakes == 1, "one reply in fifty missing lost the ECU");
    std::printf("   with one reply in fifty missing: %d samples in ten seconds, %u replies dropped\n", b.phone.samples - before, b.wire.ecu.seen.dropped);
    CHECK(b.phone.samples - before > 150, "only %d samples in ten seconds with one reply in fifty missing", b.phone.samples - before);
}

void refusesNoise() {
    Bench b;
    b.wire.ecu.noise = true;
    b.wire.ecu.powerOn(b.wire.now);
    b.run(15000);
    CHECK(!b.box.connected() && b.phone.samples == 0, "the box took a line that answers FFh to everything for an ECU");
    CHECK(b.wire.ecu.seen.noiseBytes > 10, "the noisy line was hardly spoken to (%u bytes)", b.wire.ecu.seen.noiseBytes);
}

void neverTears() {
    Bench b;
    b.wire.ecu.powerOn(b.wire.now);
    b.run(3000);
    b.wire.ecu.revWord = b.wire.ecu.tearA;
    b.wire.ecu.tear = true;
    std::set<uint16_t> words;
    for (int i = 0; i < 400; i++) {
        b.run(40);
        words.insert(b.phone.last.revWord);
    }
    CHECK(b.wire.ecu.seen.tears > 20, "only %u changes made mid-read", b.wire.ecu.seen.tears);
    for (uint16_t w : words) CHECK(w == b.wire.ecu.tearA || w == b.wire.ecu.tearB, "a torn engine speed word: %04X", w);
    CHECK(words.size() == 2, "%zu different words seen, expected both", words.size());
}

void runsTests() {
    Bench b;
    b.wire.ecu.table[rig::code::FGSTAT] = 0x04 | 0x08;       // engine stopped, or the ECU ignores test mode
    b.wire.ecu.testPercent = 10;
    b.wire.ecu.table[rig::code::SAVED_FIRST] = 0x10;
    b.wire.ecu.powerOn(b.wire.now);
    b.run(3000);
    b.phone.ask = 0x84;                                       // clear stored faults
    b.run(3000);
    CHECK(b.phone.testsPassed == 1, "clearing the faults: %d passed", b.phone.testsPassed);
    CHECK(b.wire.ecu.seen.tests == 1 && b.wire.ecu.seen.testList[7] == 0x84, "the ECU saw %u tests, last %02X", b.wire.ecu.seen.tests, b.wire.ecu.seen.testList[7]);
    CHECK(b.wire.ecu.table[rig::code::SAVED_FIRST] == 0, "the stored fault is still there");
    b.wire.ecu.testsFail = true;
    b.phone.ask = 0x82;
    b.run(4000);
    CHECK(b.phone.testsFailed == 1, "a failing coil test: %d failed", b.phone.testsFailed);
    b.phone.ask = 0x8E;
    b.run(1000);
    CHECK(b.wire.ecu.seen.forbidden == 0 && b.wire.notAllowed == 0, "8E reached the line");
    CHECK(b.box.connected(), "the box lost the ECU over the tests");

    b.wire.ecu.table[rig::code::FGSTAT] = 0x02 | 0x04;       // engine turning
    b.run(2000);
    uint32_t before = b.wire.ecu.seen.testModes;
    b.phone.ask = 0x80;
    b.run(2000);
    CHECK(b.wire.ecu.seen.testModes == before, "test mode entered with the engine turning");
}

void decodesAStream() {
    rig::AimRx rx;
    uint8_t id = 0;
    uint16_t value = 0;
    uint8_t pk[5];
    int got = 0;
    // rubbish, then packets, then a packet with a bad sum, then more packets
    for (uint8_t b : {uint8_t(0x00), uint8_t(0xA3), uint8_t(0x55)}) got += rx.feed(b, 0, id, value);
    aim::packet(1, 3000, pk);
    for (uint8_t b : pk) got += rx.feed(b, 10, id, value);
    CHECK(got == 1 && id == 1 && value == 3000 && rx.skipped == 3, "after rubbish: %d packets, %u skipped", got, rx.skipped);
    aim::packet(45, 123, pk);
    pk[4] ^= 1;
    for (uint8_t b : pk) got += rx.feed(b, 20, id, value);
    aim::packet(200, 7, pk);
    for (uint8_t b : pk) got += rx.feed(b, 30, id, value);
    CHECK(got == 2 && rx.unknown == 1 && rx.find(45)->count == 0, "a bad sum counted as a packet, or the one after it was lost");
}

}  // namespace

int main() {
    connects();
    losesAndFinds();
    survivesDrops();
    refusesNoise();
    neverTears();
    runsTests();
    decodesAStream();
    if (failures) { std::printf("%d failure(s)\n", failures); return 1; }
    std::printf("rig: the box's engine found, read, lost and refused the rig's ECU as it should; AiM decodes. All passed.\n");
    return 0;
}
