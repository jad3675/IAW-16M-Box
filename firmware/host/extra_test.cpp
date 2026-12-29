// Desk tests for what a rev D board adds: the GPS sentences, the gear, the ride log and its ring
// in flash, the spare inputs, the AiM additions and the bit-level serial output.
//
//   extra-test                 runs them all, exit code 0 if they pass
//   extra-test --gear-dump     prints the gear histogram's answers for a fixed set of ratios, for
//                              gear_check.js to set against the log viewer's own code
//   extra-test --csv           prints a short ride as the CSV a card would hold, for csv_check.js
#include <cmath>
#include <cstdio>
#include <cstring>
#include <functional>
#include <string>
#include <vector>

#include "m16_aim.h"
#include "m16_bits.h"
#include "m16_extra.h"
#include "m16_gear.h"
#include "m16_lc76g.h"
#include "m16_nmea.h"
#include "m16_ride.h"

using namespace m16;

static int failures = 0;
#define CHECK(cond, ...) do { if (!(cond)) { failures++; std::printf("FAIL %s:%d: ", __FILE__, __LINE__); std::printf(__VA_ARGS__); std::printf("\n"); } } while (0)

// ------------------------------------------------------------------ helpers

static std::string sentence(const std::string& body) {          // body without $ and checksum
    uint8_t sum = 0;
    for (char c : body) sum ^= uint8_t(c);
    char tail[8];
    std::snprintf(tail, sizeof tail, "*%02X\r\n", sum);
    return "$" + body + tail;
}

static Nmea::Got feedAll(Nmea& n, const std::string& text, uint32_t at = 1000) {
    Nmea::Got last = Nmea::Got::Nothing;
    for (char c : text) { Nmea::Got g = n.feed(c, at); if (g != Nmea::Got::Nothing) last = g; }
    return last;
}

/** NOR flash on a desk: writing can only clear bits, erasing sets a sector, and the power can go mid-write. */
struct FakeFlash : ride::Flash {
    std::vector<uint8_t> mem;
    uint32_t erases = 0, writes = 0;
    long cutAfterBytes = -1;                 // power fails once this many more bytes have been written
    bool failWrites = false;
    explicit FakeFlash(uint32_t sectors) : mem(sectors * SECTOR, 0xFF) {}
    uint32_t size() override { return uint32_t(mem.size()); }
    bool read(uint32_t at, uint8_t* out, uint32_t n) override {
        if (at + n > mem.size()) return false;
        std::memcpy(out, &mem[at], n);
        return true;
    }
    bool write(uint32_t at, const uint8_t* in, uint32_t n) override {
        if (failWrites || at + n > mem.size()) return false;
        writes++;
        for (uint32_t i = 0; i < n; i++) {
            if (cutAfterBytes == 0) return false;
            if (cutAfterBytes > 0) cutAfterBytes--;
            mem[at + i] &= in[i];
        }
        return true;
    }
    bool erase(uint32_t at) override {
        if (at % SECTOR || at >= mem.size() || cutAfterBytes == 0) return false;
        erases++;
        std::fill(mem.begin() + at, mem.begin() + at + SECTOR, 0xFF);
        return true;
    }
};

static ride::Row rowAt(uint32_t ms, uint16_t rpm) {
    ride::Row r;
    r.timeMs = ms;
    r.ecu.polling = true;
    r.ecu.revWord = uint16_t(15000000u / rpm);
    r.ecu.injWord = 1150;
    r.ecu.tps = 100; r.ecu.advance = 56; r.ecu.water = 135; r.ecu.air = 78; r.ecu.baro = 230; r.ecu.battery = 222; r.ecu.fgstat = 0x06;
    return r;
}

static void fill(ride::Ring& ring, uint32_t id, uint32_t rows, uint32_t firstMs = 0) {
    ring.start(id);
    uint8_t rec[ride::RECORD];
    for (uint32_t i = 0; i < rows; i++) { ride::pack(rowAt(firstMs + i * 33, uint16_t(3000 + i % 100)), rec); ring.append(rec); }
    ring.stop();
}

static uint32_t count(ride::Ring& ring, const ride::Ride& r, uint32_t* firstMs = nullptr, uint32_t* lastMs = nullptr) {
    static uint8_t buf[ride::Flash::SECTOR];
    ride::Ring::Reader reader(ring, r, buf);
    ride::Row row;
    uint32_t n = 0;
    while (reader.next(row)) { if (n == 0 && firstMs) *firstMs = row.timeMs; if (lastMs) *lastMs = row.timeMs; n++; }
    return n;
}

// ------------------------------------------------------------------ the road the app's own gear test rides

struct Tally { int inGear = 0, said = 0, right = 0, out = 0, stray = 0; };

/**
 * GearTest.kt's ride, statement for statement: four runs up through the gears and back, slipping
 * away from rest, a pull in each gear, a few seconds held, coasting with the clutch in, stops.
 * The GPS reports every [every] seconds, [lagS] late, with a little noise.
 */
static Tally rideRoad(gear::Tracker& tracker, const double* ratios, int nRatios, double lagS, int top = -1, double every = 1.0) {
    if (top < 0) top = nRatios;
    long long seed = 7;
    auto rnd = [&] { seed = (seed * 1103515245 + 12345) & 0x7fffffff; return double(seed) / 2147483647.0 - 0.5; };
    const double dt = 1.0 / 15;
    Tally tally;
    std::vector<std::pair<double, double>> past;
    double t = 0, v = 0, rpm = 1100, lastFix = -1;
    int g = 1;
    bool clutch = true;
    auto tick = [&] {
        rpm = clutch ? std::fmax(1100.0, rpm - 4000 * dt) : v * ratios[g - 1];
        past.push_back({t, v});
        tracker.sample(t, int(rpm + rnd() * 30));
        if (t - lastFix >= every - 1e-6) {
            lastFix = t;
            double was = past.front().second;
            for (auto it = past.rbegin(); it != past.rend(); ++it) if (it->first <= t - lagS + 1e-9) { was = it->second; break; }
            // the box stamps a fix when it arrives; the tracker allows 0.3 s on top, as the app does
            tracker.fix(t - std::fmax(0.0, lagS - 0.3), std::fmax(0.0, was + rnd() * 0.8));
        }
        int truth = clutch || v < 1 ? 0 : g;
        int said = tracker.gear();
        if (truth == 0) { tally.out++; if (said) tally.stray++; }
        else { tally.inGear++; if (said) { tally.said++; if (said == truth) tally.right++; } }
        t += dt;
    };
    auto step = [&](double secs, const std::function<void()>& each) { for (long i = 0, n = std::lround(secs / dt); i < n; i++) { each(); tick(); } };
    auto shift = [&](int to) { clutch = true; step(0.25, [] {}); g = to; clutch = false; };
    for (int lap = 0; lap < 4; lap++) {
        clutch = true; v = 0; g = 1; step(3.0, [] {});
        step(1.2, [&] { v += 9 * dt; }); clutch = false;
        for (int gi = 1; gi <= top; gi++) {
            int to = lap % 2 == 1 ? 7000 : 5200;
            while (v * ratios[g - 1] < to) step(dt, [&] { v += std::fmax(4.0, 22.0 - gi * 3) * dt; });
            step(gi == top ? 25.0 : 6.0, [&] { v += rnd() * 0.2; });
            if (gi < top) shift(gi + 1);
        }
        clutch = true; step(6.0, [&] { v = std::fmax(0.0, v - 6 * dt); });
        clutch = false;
        for (int gi = top - 1; gi >= 2; gi--) { shift(gi); step(3.0, [&] { v = std::fmax(8.0, v - 9 * dt); }); }
        clutch = true; step(8.0, [&] { v = std::fmax(0.0, v - 25 * dt); });
    }
    return tally;
}

/** A fixed, made-up spread of ratios: clumps near a gearbox's six gears with scatter, and strays. Shared with gear_check.js. */
static std::vector<double> dumpRatios(const double* real, double skew) {
    std::vector<double> out;
    long long seed = 11;
    auto rnd = [&] { seed = (seed * 1103515245 + 12345) & 0x7fffffff; return double(seed) / 2147483647.0; };
    static const int HOW_MANY[6] = {9, 22, 31, 40, 55, 160};
    for (int gi = 0; gi < 6; gi++)
        for (int i = 0; i < HOW_MANY[gi]; i++) out.push_back(real[gi] * skew * (1 + (rnd() - 0.5) * 0.03));
    for (int i = 0; i < 25; i++) out.push_back(12 + rnd() * 300);
    return out;
}

static void gearDump() {
    double real[6], seeds[6];
    gear::GEARBOXES[0].ratios(15, 36, real);
    gear::GEARBOXES[2].ratios(15, 38, seeds);
    for (int pass = 0; pass < 2; pass++) {
        gear::Model model;
        if (pass == 0) model.seed(seeds, 6); else model.seed(nullptr, 0);
        for (double r : dumpRatios(real, 1.031)) model.add(r);
        model.solve();
        std::printf("%s %d", pass == 0 ? "seeded" : "bare", model.count());
        for (int i = 0; i < model.count(); i++) std::printf(" %.9f", model.ratio(i));
        std::printf("\nclassify");
        for (int k = 0; k < 120; k++) std::printf(" %d", model.classify(20 * std::exp(k * 0.02)));
        std::printf("\n");
    }
}

static std::vector<ride::Row> shortRide() {
    std::vector<ride::Row> rows;
    for (int i = 0; i < 90; i++) {
        ride::Row r = rowAt(uint32_t(i * 33), uint16_t(4000 + i * 10));
        r.gear = i > 40 ? 3 : 0;
        r.fix.valid = i >= 30;
        r.fixNew = i >= 30 && i % 30 == 0;
        r.fix.lat1e7 = 481173000 + (i / 30) * 100; r.fix.lon1e7 = 115166667;      // the position only moves with a new fix
        r.fix.kmh100 = uint16_t(6000 + (i / 30) * 250); r.fix.course10 = 2715; r.fix.sats = 11; r.fix.hdop10 = 9; r.fix.altM = 240;
        r.fix.utc = 851721243 + uint32_t(i / 30);
        r.motion.valid = true;
        r.motion.accelMg[0] = 12; r.motion.accelMg[1] = -340; r.motion.accelMg[2] = 1000;
        r.motion.gyroDps10[0] = -15; r.motion.gyroDps10[1] = 0; r.motion.gyroDps10[2] = 1234;
        r.ecu.analogValid = 1; r.ecu.mv[0] = 2500; r.ecu.lambda1000[0] = 1000;
        r.spare.valid = true; r.spare.ainMv[0] = 1234; r.spare.ainMv[1] = -3; r.spare.thermMv = 1650; r.spare.rail5Mv = 5012; r.spare.supplyMv = 13870;
        r.spare.button = i == 50;
        rows.push_back(r);
    }
    return rows;
}

static void csvDump() {
    std::printf("%s\n", ride::COLUMNS);
    char line[ride::LINE_CAP];
    for (const ride::Row& r : shortRide()) if (ride::line(r, line, sizeof line)) std::printf("%s\n", line);
}

// ------------------------------------------------------------------ the tests

static void testBoardAndInputs() {
    Board b;
    char words[120];
    CHECK(b.words(words, sizeof words) && !std::strcmp(words, "board=B flashmb=0 adc2=0 motion=0 gps=0 card=0 can=0 heard=0 ridelog=0"), "a bare board says: %s", words);
    b.parts = part::ADC2 | part::MOTION | part::CAN | part::FLASH_LOG;
    b.flashMb = 16;
    CHECK(b.revD() && b.words(words, sizeof words) && !std::strcmp(words, "board=D flashmb=16 adc2=1 motion=1 gps=0 card=0 can=1 heard=0 ridelog=1"), "a rev D says: %s", words);
    CHECK(b.words(words, 10) == 0, "words that do not fit are not cut short");
    b.parts = part::MOTION | part::GPS;                       // parts without the second ADC: not called a D
    CHECK(!b.revD(), "a board is a D by its second ADC and nothing else");

    // 5.000 V at the plug is 2.500 V at the chip: 20000 counts of 125 uV
    CHECK(extra::adc2Mv(0, 20000) == 5000 && extra::adc2Mv(1, 20000) == 5000 && extra::adc2Mv(3, 20000) == 5000, "halved inputs");
    CHECK(extra::adc2Mv(2, 13200) == 1650, "the thermistor input is read straight: %d", int(extra::adc2Mv(2, 13200)));
    CHECK(extra::adc2Mv(0, -8) == -2, "a little below ground stays negative");
    CHECK(extra::thermOhm(1650) == 4700, "half the supply is the pull-up's own value: %u", unsigned(extra::thermOhm(1650)));
    CHECK(extra::thermOhm(3300) == 0 && extra::thermOhm(3260) == 0 && extra::thermOhm(0) == 0, "open and shorted read as nothing");
    CHECK(extra::thermOhm(1158) == 2540, "a 2.54 k sensor: %u", unsigned(extra::thermOhm(1158)));
    CHECK(extra::supplyMv(1261) == 13871 && extra::supplyMv(0) == 0 && extra::supplyMv(9000) == 65535, "supply through 100 k over 10 k");

    // +1 g on z, 100 degrees a second on x: 4098 and 2857 counts
    uint8_t raw[12] = {0x29, 0x0B, 0, 0, 0xFF, 0xFF, 0, 0, 0x00, 0x80, 0x02, 0x10};
    Motion m = extra::motion(raw);
    CHECK(m.valid && m.gyroDps10[0] == 999 && m.gyroDps10[1] == 0 && m.gyroDps10[2] == 0, "gyro %d %d %d", m.gyroDps10[0], m.gyroDps10[1], m.gyroDps10[2]);
    CHECK(m.accelMg[0] == 0 && m.accelMg[1] == -7995 && m.accelMg[2] == 999, "accel %d %d %d", m.accelMg[0], m.accelMg[1], m.accelMg[2]);

    char t[24];
    CHECK(extra::utcFrom(2026, 12, 27, 21, 14, 3) == 851721243u, "seconds since 2000: %u", unsigned(extra::utcFrom(2026, 12, 27, 21, 14, 3)));
    CHECK(extra::utcFrom(2028, 2, 29, 23, 59, 59) == 888796799u, "a leap day");
    CHECK(extra::utcFrom(2000, 1, 1, 0, 0, 0) == 0 && extra::utcFrom(2026, 13, 1, 0, 0, 0) == 0 && extra::utcFrom(1999, 1, 1, 0, 0, 0) == 0, "dates that are not");
    CHECK(extra::isoTime(851721243u, t, sizeof t) == 20 && !std::strcmp(t, "2026-12-27T21:14:03Z"), "time as text: %s", t);
    CHECK(extra::isoTime(888796799u, t, sizeof t) && !std::strcmp(t, "2028-02-29T23:59:59Z"), "leap day as text: %s", t);
    for (uint32_t u = 820540800u; u < 820540800u + 86400u * 1500; u += 86400u * 37 + 3601) {     // there and back, through four years
        extra::isoTime(u, t, sizeof t);
        unsigned y, mo, d, h, mi, s;
        std::sscanf(t, "%u-%u-%uT%u:%u:%uZ", &y, &mo, &d, &h, &mi, &s);
        CHECK(extra::utcFrom(y, mo, d, h, mi, s) == u, "%u became %s", unsigned(u), t);
    }
    CHECK(extra::isoTime(1, t, 10) == 0, "no room is no text");

    Fix f;
    f.valid = true; f.atMs = 10000;
    CHECK(extra::fixFresh(f, 10000) && extra::fixFresh(f, 12499) && !extra::fixFresh(f, 12500) && extra::fixFresh(f, 9999), "a fix is good for two and a half seconds");
    f.valid = false;
    CHECK(!extra::fixFresh(f, 10000), "no fix is never fresh");

    // the frames: each within twenty bytes, values where docs/link.md says
    uint8_t fr[20];
    b.parts = 0x0123; b.flashMb = 16;
    CHECK(extra::frame::board(b, 1, 15, 36, extra::frame::Log::Card, 0x0207, 500, 0xBEEF, 3, fr) == 15 && fr[0] == 0x09 && fr[1] == 0x23 && fr[2] == 0x01 && fr[3] == 16 &&
          fr[4] == 1 && fr[5] == 15 && fr[6] == 36 && fr[7] == 1 && fr[8] == 0x07 && fr[9] == 0x02 && fr[10] == 0xF4 && fr[11] == 0x01 && fr[12] == 0xEF && fr[13] == 0xBE && fr[14] == 3, "board frame");
    f.valid = true; f.lat1e7 = -391020576; f.lon1e7 = 115166667; f.kmh100 = 12118; f.course10 = 2715; f.sats = 11; f.hdop10 = 9; f.altM = -12;
    CHECK(extra::frame::gps(f, 4, fr) == 19 && fr[0] == 0x0A && fr[1] == 1 && fr[2] == 0xE0 && fr[5] == 0xE8 && fr[6] == 0xCB && fr[9] == 0x06 &&
          fr[10] == 0x56 && fr[11] == 0x2F && fr[12] == 0x9B && fr[13] == 0x0A && fr[14] == 11 && fr[15] == 9 && fr[16] == 4 && fr[17] == 0xF4 && fr[18] == 0xFF, "GPS frame");
    CHECK(extra::frame::motion(m, fr) == 13 && fr[0] == 0x0B && fr[5] == 0xE7 && fr[6] == 0x03 && fr[7] == 0xE7 && fr[8] == 0x03, "motion frame");
    Spare sp;
    sp.valid = true; sp.button = true; sp.ainMv[0] = 1234; sp.ainMv[1] = -3; sp.thermMv = 1650; sp.rail5Mv = 5012; sp.supplyMv = 13870;
    CHECK(extra::frame::spare(sp, fr) == 12 && fr[0] == 0x0C && fr[1] == 3 && fr[2] == 0xD2 && fr[3] == 0x04 && fr[4] == 0xFD && fr[5] == 0xFF && fr[10] == 0x2E && fr[11] == 0x36, "spare inputs frame");
}

static void testNmea() {
    Nmea n;
    // the sentence every NMEA description quotes, its own checksum included
    CHECK(feedAll(n, "$GPRMC,123519,A,4807.038,N,01131.000,E,022.4,084.4,230394,003.1,W*6A\r\n", 777) == Nmea::Got::Position, "the classic RMC");
    CHECK(n.fix.valid && n.fix.count == 1 && n.fix.atMs == 777, "valid %d count %u at %u", n.fix.valid, unsigned(n.fix.count), unsigned(n.fix.atMs));
    CHECK(n.fix.lat1e7 == 481173000 && n.fix.lon1e7 == 115166667, "position %d %d", int(n.fix.lat1e7), int(n.fix.lon1e7));
    CHECK(n.fix.kmh100 == 4148 && n.fix.course10 == 844, "22.4 knots is 41.48 km/h: %u, course %u", n.fix.kmh100, n.fix.course10);
    CHECK(n.fix.utc == 0, "a date from 1994 is a receiver that does not know the date");
    CHECK(feedAll(n, "$GPGGA,123519,4807.038,N,01131.000,E,1,08,0.9,545.4,M,46.9,M,,*47\r\n") == Nmea::Got::Detail, "the classic GGA");
    CHECK(n.fix.sats == 8 && n.fix.hdop10 == 9 && n.fix.altM == 545, "sats %u hdop %u alt %d", n.fix.sats, n.fix.hdop10, n.fix.altM);
    CHECK(n.good == 2 && n.bad == 0, "good %u bad %u", unsigned(n.good), unsigned(n.bad));

    // as an LC76G writes them: GN talker, six decimals of minutes, milliseconds, south and west
    CHECK(feedAll(n, sentence("GNRMC,211403.000,A,3906.123456,S,08430.654321,W,65.432,271.50,271226,,,A,V"), 2000) == Nmea::Got::Position, "an LC76G RMC");
    CHECK(n.fix.lat1e7 == -391020576 && n.fix.lon1e7 == -845109054, "south and west: %d %d", int(n.fix.lat1e7), int(n.fix.lon1e7));
    CHECK(n.fix.kmh100 == 12118 && n.fix.course10 == 2715, "speed %u course %u", n.fix.kmh100, n.fix.course10);
    CHECK(n.fix.utc == 851721243u && n.fix.count == 2, "date and time: %u", unsigned(n.fix.utc));

    // no position: the fix goes invalid, the last position stays for whoever wants it, the clock is still taken
    CHECK(feedAll(n, sentence("GNRMC,211404.000,V,,,,,,,271226,,,N,V")) == Nmea::Got::Position, "RMC with no fix");
    CHECK(!n.fix.valid && n.fix.count == 3 && n.fix.lat1e7 == -391020576 && n.fix.utc == 851721244u, "no fix: valid %d count %u utc %u", n.fix.valid, unsigned(n.fix.count), unsigned(n.fix.utc));
    // standing still: no course given, speed zero
    CHECK(feedAll(n, sentence("GNRMC,211405.000,A,3906.123456,N,08430.654321,E,0.000,,271226,,,A,V")) == Nmea::Got::Position && n.fix.valid && n.fix.kmh100 == 0 && n.fix.course10 == 2715, "standing still keeps the last course");

    uint32_t before = n.fix.count;
    CHECK(feedAll(n, "$GNRMC,211406.000,A,3906.123456,N,08430.654321,E,10.000,,271226,,,A,V*00\r\n") == Nmea::Got::Nothing && n.bad == 1, "a wrong checksum is dropped");
    std::string cut = sentence("GNRMC,211406.000,A,3906.123456,N,08430.654321,E,10.000,,271226,,,A,V");
    CHECK(feedAll(n, cut.substr(0, 30) + "\r\n") == Nmea::Got::Nothing, "a sentence cut short is dropped");
    CHECK(feedAll(n, "$GNRMC,2114" + cut) == Nmea::Got::Position, "a new $ starts again");
    CHECK(feedAll(n, "\xff\x00garbage,,,*\n$" + std::string(300, 'x') + "\n" + sentence("GNGSA,A,3,01,02,,,,,,,,,,,1.2,0.9,0.8,1")) == Nmea::Got::Other, "noise, an endless line, then a sentence it has no use for");
    CHECK(n.fix.count == before + 1, "only the sound RMC counted: %u", unsigned(n.fix.count - before));
    // numbers that are not numbers
    CHECK(feedAll(n, sentence("GNRMC,211407.000,A,39x6.123456,N,08430.654321,E,10.000,,271226,,,A,V")) == Nmea::Got::Position && !n.fix.valid, "a latitude with a letter in it");
    CHECK(feedAll(n, sentence("GNRMC,211407.000,A,9906.123456,N,08430.654321,E,10.000,,271226,,,A,V")) == Nmea::Got::Position && !n.fix.valid, "99 degrees north");
    CHECK(feedAll(n, sentence("GNRMC,211407.000,A,3966.123456,N,08430.654321,E,10.000,,271226,,,A,V")) == Nmea::Got::Position && !n.fix.valid, "66 minutes");
    CHECK(feedAll(n, sentence("GNRMC,211407.000,A,3906.123456,N,08430.654321,E,-1,,271226,,,A,V")) == Nmea::Got::Position && !n.fix.valid, "a negative speed");
    CHECK(feedAll(n, sentence("GNRMC,A")) == Nmea::Got::Other, "an RMC with nothing in it");

    // one character at a time, with the clock moving: the stamp is the moment the sentence ended
    Nmea slow;
    std::string s = sentence("GPRMC,010203.00,A,0000.000001,N,00000.000001,E,1.0,0.0,010127,,,A");
    Nmea::Got got = Nmea::Got::Nothing;
    for (size_t i = 0; i < s.size(); i++) got = slow.feed(s[i], uint32_t(5000 + i));
    CHECK(got == Nmea::Got::Position && slow.fix.atMs == uint32_t(5000 + s.size() - 1) && slow.fix.kmh100 == 185, "stamp %u speed %u", unsigned(slow.fix.atMs), slow.fix.kmh100);
    CHECK(slow.fix.lat1e7 == 0 && slow.fix.lon1e7 == 0, "a millionth of a minute is under a ten-millionth of a degree");
}

static void testGear() {
    double real[6];
    gear::GEARBOXES[0].ratios(15, 36, real);
    // a 916 on stock gearing does about 28 km/h per 1000 rpm in top and about 10 in first
    CHECK(std::fabs(1000 / real[5] - 28.4) < 0.5 && std::fabs(1000 / real[0] - 9.9) < 0.3, "top %f first %f", 1000 / real[5], 1000 / real[0]);
    for (int i = 0; i < 5; i++) CHECK(real[i] > real[i + 1], "gears in order");
    double shorter[6];
    gear::GEARBOXES[0].ratios(14, 36, shorter);
    CHECK(std::fabs(shorter[3] / real[3] - 15.0 / 14) < 1e-9, "one tooth off the front shortens every gear by a fifteenth");
    CHECK(gear::GEARBOX_COUNT == 3 && !std::strcmp(gear::GEARBOXES[1].name, "748") && gear::GEARBOXES[1].front == 14 && gear::GEARBOXES[1].rear == 38, "the gearboxes on file");

    // with the gearbox known, the ride is read from the first pull
    for (double lag : {0.3, 0.8}) {
        gear::Model model(real, 6);
        gear::Tracker tracker(model);
        Tally s = rideRoad(tracker, real, 6, lag);
        CHECK(double(s.right) / s.said > 0.85, "lag %.1f: right %d of %d", lag, s.right, s.said);
        CHECK(double(s.said) / s.inGear > 0.7, "lag %.1f: said %d of %d", lag, s.said, s.inGear);
        CHECK(double(s.stray) / s.out < 0.35, "lag %.1f: a gear shown %d of %d samples out of gear", lag, s.stray, s.out);
    }
    // ten fixes a second, as the box sets its receiver to: no worse than one
    for (double lag : {0.1, 0.3, 0.8}) {
        gear::Model model(real, 6), slowModel(real, 6);
        gear::Tracker tracker(model), slowTracker(slowModel);
        Tally s = rideRoad(tracker, real, 6, lag, -1, 0.1), one = rideRoad(slowTracker, real, 6, lag);
        CHECK(double(s.right) / s.said > double(one.right) / one.said && double(s.said) / s.inGear > double(one.said) / one.inGear,
              "ten a second, lag %.1f: right %d of %d", lag, s.right, s.said);
        CHECK(double(s.stray) / s.out <= double(one.stray) / one.out, "ten a second, lag %.1f: stray %d of %d", lag, s.stray, s.out);
    }
    {   // seeds that are wrong together are corrected by one factor: the 996's primary and two teeth more at the back
        double seeds[6];
        gear::GEARBOXES[2].ratios(15, 38, seeds);
        CHECK(std::fabs(seeds[5] / real[5] - 1) > 0.02, "the seeds are meant to be out");
        gear::Model model(seeds, 6);
        gear::Tracker tracker(model);
        rideRoad(tracker, real, 6, 0.5);
        model.solve();
        for (int i = 0; i < 6; i++) CHECK(std::fabs(model.ratio(i) / real[i] - 1) < 0.02, "gear %d: %f against %f", i + 1, model.ratio(i), real[i]);
    }
    {   // with nothing told, the gears are found and numbered from the bottom
        gear::Model model;
        CHECK(model.classify(real[2]) == 0, "no gears known, none called");
        gear::Tracker tracker(model);
        rideRoad(tracker, real, 6, 0.4);
        model.solve();
        CHECK(model.count() == 6, "%d gears found", model.count());
        for (int i = 0; i < model.count() && i < 6; i++) CHECK(std::fabs(model.ratio(i) / real[i] - 1) < 0.02, "gear %d: %f against %f", i + 1, model.ratio(i), real[i]);
        CHECK(model.classify(real[2] * 1.01) == 3 && model.classify(real[5]) == 6, "third and top");
        CHECK(model.classify(std::sqrt(real[4] * real[5])) == 0, "halfway between fifth and top is neither");
        gear::Model low;
        gear::Tracker lowTracker(low);
        rideRoad(lowTracker, real, 6, 0.4, 3);
        low.solve();
        CHECK(low.count() == 3 && low.classify(real[1]) == 2, "a ride in the bottom three numbers them 1 to 3: %d found", low.count());
    }
    {   // no speed, too slow or a stop says nothing
        gear::Model model(real, 6);
        gear::Tracker tracker(model);
        double t = 0;
        for (int i = 0; i < 60; i++) { tracker.sample(t, 4000); if (i % 15 == 0) tracker.fix(t, 4000 / real[2]); t += 1.0 / 15; }
        CHECK(tracker.gear() == 3, "third: %d", tracker.gear());
        for (int i = 0; i < 60; i++) { tracker.sample(t, 4000); t += 1.0 / 15; }
        CHECK(tracker.gear() == 0, "GPS gone: the gear is not kept for ever");
        for (int i = 0; i < 60; i++) { tracker.sample(t, 1100); if (i % 15 == 0) tracker.fix(t, 8.0); t += 1.0 / 15; }
        CHECK(tracker.gear() == 0, "walking pace says nothing");
        // hours in: the clock is large and the answers are the same
        t = 40000;
        for (int i = 0; i < 60; i++) { tracker.sample(t, 6000); if (i % 15 == 0) tracker.fix(t, 6000 / real[4]); t += 1.0 / 15; }
        CHECK(tracker.gear() == 5, "fifth, eleven hours in: %d", tracker.gear());
        tracker.reset();
        CHECK(tracker.gear() == 0, "reset");
        for (int i = 0; i < 60; i++) { tracker.sample(t, 6000); if (i % 15 == 0) tracker.fix(t, 6000 / real[0]); t += 1.0 / 15; }
        CHECK(tracker.gear() == 1, "first after a reset: %d", tracker.gear());
    }
}

static void testAim() {
    Snapshot s;
    s.polling = true;
    s.revWord = 5000; s.tps = 100; s.water = 135; s.air = 78; s.battery = 222; s.analogValid = 1; s.lambda1000[0] = 1000;
    uint8_t pk[5];
    int plain = 0, withRoad = 0, speed = 0, gearN = 0;
    aim::Road road;
    road.speedValid = true; road.kmh10 = 1234; road.gear = 4;
    for (int t = 0; t < 100; t++) {
        uint8_t a[5], b[5];
        bool hadPlain = aim::tick(uint8_t(t), s, a);
        bool had = aim::tick(uint8_t(t), s, b, road);
        if (hadPlain) { plain++; CHECK(had && !std::memcmp(a, b, 5), "tick %d: road speed changed a packet that was there before", t); }
        if (had) {
            withRoad++;
            CHECK(b[1] == 0xA3 && b[4] == uint8_t(b[0] + b[1] + b[2] + b[3]), "framing");
            if (b[0] == aim::CH_SPEED) { speed++; CHECK(b[2] == 0x04 && b[3] == 0xD2, "123.4 km/h is 1234"); }
            if (b[0] == aim::CH_GEAR) { gearN++; CHECK(b[2] == 0 && b[3] == 4, "fourth"); }
        }
    }
    CHECK(plain == 39, "without a GPS the box sends what it always did: %d packets a second", plain);
    CHECK(speed == 10 && gearN == 5 && withRoad == 54, "speed %d, gear %d, %d in all", speed, gearN, withRoad);
    road.gear = 0; road.speedValid = false;
    int n = 0;
    for (int t = 0; t < 100; t++) n += aim::tick(uint8_t(t), s, pk, road);
    CHECK(n == 39, "no fix and no gear: nothing extra, %d", n);
    s.polling = false;
    road.speedValid = true; road.gear = 3;
    n = 0;
    for (int t = 0; t < 100; t++) n += aim::tick(uint8_t(t), s, pk, road);
    CHECK(n == 0, "no ECU, nothing sent, road speed or not");
}

static void testBits() {
    // every byte, alone and in a packet, read back the way a UART would: sample the middle of each bit
    auto decode = [](const bits::Run* runs, size_t n, std::vector<uint8_t>& out) {
        std::vector<bool> line;
        for (size_t i = 0; i < n; i++) for (int b = 0; b < runs[i].bits; b++) line.push_back(runs[i].high);
        for (int i = 0; i < 12; i++) line.push_back(true);          // the line is left high afterwards
        size_t at = 0;
        while (at < line.size()) {
            if (line[at]) { at++; continue; }                       // waiting for a start bit
            if (at + 9 >= line.size() || !line[at + 9]) return false;
            uint8_t v = 0;
            for (int b = 0; b < 8; b++) v |= uint8_t(line[at + 1 + b]) << b;
            out.push_back(v);
            at += 10;
        }
        return true;
    };
    bits::Run runs[64];
    for (int v = 0; v < 256; v++) {
        uint8_t b = uint8_t(v);
        size_t n = bits::runs(&b, 1, runs, 64);
        std::vector<uint8_t> back;
        CHECK(n >= 2 && n <= 10 && !runs[0].high && runs[n - 1].high && decode(runs, n, back) && back.size() == 1 && back[0] == b, "byte %02X", v);
        int total = 0;
        for (size_t i = 0; i < n; i++) total += runs[i].bits;
        CHECK(total == 10, "byte %02X is %d bit times", v, total);
    }
    uint8_t pk[5];
    aim::packet(aim::CH_WATER, 1800, pk);                            // 11 A3 07 08 C3
    size_t n = bits::runs(pk, 5, runs, 64);
    std::vector<uint8_t> back;
    CHECK(n > 0 && n <= 50 && decode(runs, n, back) && back.size() == 5 && !std::memcmp(back.data(), pk, 5), "an AiM packet there and back, %u runs", unsigned(n));
    uint8_t worst[5] = {0x55, 0x55, 0x55, 0x55, 0x55};               // every bit different from the last
    CHECK(bits::runs(worst, 5, runs, 64) == 50, "the most runs five bytes can make");
    CHECK(bits::runs(worst, 5, runs, 49) == 0, "too little room is refused, not cut short");
    CHECK(bits::runs(worst, 0, runs, 64) == 0, "nothing to send");

    // where the edges fall for 19200 baud on an 8 MHz clock: a bit is 416.67 ticks
    CHECK(bits::edge(0, 8000000, 19200) == 0 && bits::edge(1, 8000000, 19200) == 417 && bits::edge(3, 8000000, 19200) == 1250 && bits::edge(50, 8000000, 19200) == 20833, "edges");
    double worstOff = 0;
    for (uint32_t b = 0; b <= 50; b++) worstOff = std::fmax(worstOff, std::fabs(double(bits::edge(b, 8000000, 19200)) - b * 8000000.0 / 19200));
    CHECK(worstOff <= 0.5, "no edge in a packet is more than half a tick from where it should be: %.3f", worstOff);
    CHECK(bits::edge(10, 8000000, 19200) < 32768, "the longest run fits the pulse generator's fifteen bits");
}

static void testRows() {
    std::vector<ride::Row> rows = shortRide();
    uint8_t rec[ride::RECORD];
    char a[ride::LINE_CAP], b[ride::LINE_CAP];
    for (const ride::Row& r : rows) {
        ride::pack(r, rec);
        ride::Row back;
        CHECK(ride::unpack(rec, back), "a record just packed does not unpack");
        size_t la = ride::line(r, a, sizeof a), lb = ride::line(back, b, sizeof b);
        CHECK(la > 0 && la == lb && !std::strcmp(a, b), "row at %u ms reads differently after packing:\n  %s\n  %s", unsigned(r.timeMs), a, b);
        int commas = 0, want = 0;
        for (const char* p = a; *p; p++) commas += *p == ',';
        for (const char* p = ride::COLUMNS; *p; p++) want += *p == ',';
        CHECK(commas == want, "%d fields for %d columns", commas + 1, want + 1);
    }
    // one row, every field, by hand
    ride::line(rows[60], a, sizeof a);
    const char* want = "1.980,4601,100,16.9,2.300,28.0,80,23,747,13.87,06,65.0,70.8,48.117320,11.516666,0.11,-3.33,9.80,1.000,,2.500,,3,"
                       "2026-12-27T21:14:05Z,11,0.9,271.5,240,-1.5,0.0,123.4,1.234,-0.003,4700,5.012,13.87,";
    CHECK(!std::strcmp(a, want), "a full row:\n  got  %s\n  want %s", a, want);
    ride::line(rows[50], a, sizeof a);
    CHECK(a[std::strlen(a) - 1] == '1' && std::strstr(a, ",,11,") != nullptr, "the button marks its row, and the time is only on rows with a new fix: %s", a);
    // a row with nothing but the ECU
    ride::Row bare = rowAt(5, 3000);
    ride::line(bare, a, sizeof a);
    CHECK(!std::strcmp(a, "0.005,3000,100,16.9,2.300,28.0,80,23,747,13.87,06,,,,,,,,,,,,,,,,,,,,,,,,,,"), "a bare row: %s", a);
    CHECK(ride::line(rows[60], a, 100) == 0, "a line that does not fit is not cut short");
    CHECK(std::strlen(ride::COLUMNS) < ride::LINE_CAP, "the header fits a line");

    // damage: any one bit flipped is caught
    ride::pack(rows[60], rec);
    ride::Row back;
    int caught = 0;
    for (size_t bit = 0; bit < ride::RECORD * 8; bit++) {
        rec[bit / 8] ^= uint8_t(1 << bit % 8);
        caught += !ride::unpack(rec, back);
        rec[bit / 8] ^= uint8_t(1 << bit % 8);
    }
    CHECK(caught == int(ride::RECORD * 8), "%d of %d single-bit faults caught", caught, int(ride::RECORD * 8));
    uint8_t blank[ride::RECORD];
    std::memset(blank, 0xFF, sizeof blank);
    CHECK(!ride::unpack(blank, back), "blank flash is not a record");
    std::memset(blank, 0, sizeof blank);
    CHECK(!ride::unpack(blank, back), "zeros are not a record");
}

static void testRing() {
    using ride::Ring;
    const uint32_t PER = Ring::PER_SECTOR;
    CHECK(PER == 56 && Ring::HEADER + PER * ride::RECORD <= ride::Flash::SECTOR, "%u records a sector", unsigned(PER));
    static uint8_t buf[ride::Flash::SECTOR];
    ride::Ride list[8];

    {   // an empty chip: nothing listed, nothing erased to start a ride
        FakeFlash flash(16);
        Ring ring(flash);
        CHECK(ring.begin() && ring.rides(list, 8) == 0 && ring.maxRide() == 0, "an empty ring");
        fill(ring, 1, 100);
        CHECK(flash.erases == 0, "blank sectors are not erased again: %u erases", unsigned(flash.erases));
        CHECK(ring.rides(list, 8) == 1 && list[0].id == 1 && list[0].sectors == 2 && count(ring, list[0]) == 100, "100 rows in two sectors");
        fill(ring, 2, PER);                   // exactly a sector
        fill(ring, 3, 1);
        CHECK(ring.rides(list, 8) == 3 && list[1].sectors == 1 && count(ring, list[1]) == PER && count(ring, list[2]) == 1, "a full sector, then a single row");
        uint32_t first = 9, last = 9;
        count(ring, list[0], &first, &last);
        CHECK(first == 0 && last == 99 * 33, "rows come back in order: %u to %u", unsigned(first), unsigned(last));

        // the box restarts: the ring picks up where it was, and numbering carries on
        Ring again(flash);
        CHECK(again.begin() && again.maxRide() == 3 && again.rides(list, 8) == 3 && again.seq() == ring.seq(), "after a restart: %u rides", unsigned(again.maxRide()));
        fill(again, 4, 10);
        CHECK(again.rides(list, 8) == 4 && list[3].id == 4 && list[3].firstSector == 4, "the next ride goes after the last: sector %u", unsigned(list[3].firstSector));
        // copied to a card up to ride 2: only 3 and 4 are still listed
        CHECK(again.rides(list, 8, list[1].lastSeq) == 2 && list[0].id == 3 && list[1].id == 4, "rides already copied are not listed");
        CHECK(again.rides(list, 2) == 2 && list[0].id == 3 && list[1].id == 4, "a short list keeps the newest");
        CHECK(again.rides(list, 2, 0, true) == 2 && list[0].id == 1 && list[1].id == 2, "or, asked, the oldest");
        CHECK(again.rides(list, 1, list[0].lastSeq, true) == 1 && list[0].id == 2, "the oldest not yet copied is the one to copy next: ride %u", unsigned(list[0].id));
        CHECK(again.rides(list, 8, 0xFFFFFFFFu) == 0, "all copied");
    }
    {   // round the ring: the oldest ride is run over, a sector at a time
        FakeFlash flash(8);
        Ring ring(flash);
        ring.begin();
        fill(ring, 1, PER * 3);
        fill(ring, 2, PER * 3);
        CHECK(ring.rides(list, 8) == 2 && flash.erases == 0, "six of eight sectors used");
        fill(ring, 3, PER * 4);                // needs four: two blank, two of ride 1's
        int n = ring.rides(list, 8);
        CHECK(n == 3 && list[0].id == 1 && list[0].sectors == 1 && list[1].id == 2 && list[1].sectors == 3 && list[2].id == 3 && list[2].sectors == 4,
              "%d rides: %u/%u %u/%u %u/%u", n, unsigned(list[0].id), unsigned(list[0].sectors), unsigned(list[1].id), unsigned(list[1].sectors), unsigned(list[2].id), unsigned(list[2].sectors));
        CHECK(flash.erases == 2, "%u sectors erased to make room", unsigned(flash.erases));
        uint32_t first = 0;
        CHECK(count(ring, list[0], &first) == PER && first == PER * 2 * 33, "what is left of ride 1 is its last sector, from %u ms", unsigned(first));
        CHECK(count(ring, list[2]) == PER * 4, "the new ride is whole");
        // a ride longer than the whole ring keeps its newest part
        fill(ring, 4, PER * 11);
        n = ring.rides(list, 8);
        uint32_t last = 0;
        CHECK(n == 1 && list[0].id == 4 && list[0].sectors == 8 && count(ring, list[0], &first, &last) == PER * 8 && last == (PER * 11 - 1) * 33 && first == PER * 3 * 33,
              "a ride longer than the ring: %d rides, %u sectors, %u to %u ms", n, unsigned(list[0].sectors), unsigned(first), unsigned(last));
        Ring again(flash);
        again.begin();
        CHECK(again.rides(list, 8) == 1 && list[0].sectors == 8 && again.maxRide() == 4, "and it is found again after a restart");
    }
    {   // the key goes off mid-write: every record before the cut is there, the torn one is not, and the next ride is sound
        for (long cut : {0L, 7L, 16L, 16L + 71L, 16L + 72L, 16L + 72L * 16 + 30, 16L + 72L * 40}) {
            FakeFlash flash(8);
            Ring ring(flash);
            ring.begin();
            flash.cutAfterBytes = cut;
            ring.start(1);
            uint8_t rec[ride::RECORD];
            for (uint32_t i = 0; i < 48; i++) { ride::pack(rowAt(i * 33, 4000), rec); ring.append(rec); }
            flash.cutAfterBytes = -1;                               // power back
            Ring after(flash);
            CHECK(after.begin(), "ring after a cut at %ld", cut);
            int n = after.rides(list, 8);
            long whole = cut < 16 ? 0 : (cut - 16) / 72;
            if (cut < 16) CHECK(n == 0, "cut at %ld, inside the sector's header: %d rides", cut, n);
            else CHECK(n == 1 && count(after, list[0]) == uint32_t(whole), "cut at %ld: %u records back, %ld written whole", cut, n ? unsigned(count(after, list[0])) : 0u, whole);
            fill(after, 2, 20);
            n = after.rides(list, 8);
            CHECK(n >= 1 && list[n - 1].id == 2 && count(after, list[n - 1]) == 20, "the ride after a cut at %ld is whole", cut);
        }
    }
    {   // a chip that refuses writes: the ride goes on, the failure is counted, nothing is made up
        FakeFlash flash(8);
        Ring ring(flash);
        ring.begin();
        flash.failWrites = true;
        fill(ring, 1, 40);
        CHECK(ring.failed > 0 && ring.rides(list, 8) == 0, "%u failures counted", unsigned(ring.failed));
        flash.failWrites = false;
        fill(ring, 2, 40);
        CHECK(ring.rides(list, 8) == 1 && list[0].id == 2 && count(ring, list[0]) == 40, "and the next ride is kept");
    }
    {   // damage in the middle: one record lost, the rest read; other people's data in the region is not a ride
        FakeFlash flash(8);
        for (size_t i = 0; i < flash.mem.size(); i++) flash.mem[i] = uint8_t(i * 7 + i / 4096);     // whatever was there before
        Ring ring(flash);
        CHECK(ring.begin() && ring.rides(list, 8) == 0, "a region full of something else holds no rides");
        fill(ring, 1, 100);
        CHECK(flash.erases == 2 && ring.rides(list, 8) == 1 && count(ring, list[0]) == 100, "sectors that are not blank are erased first");
        flash.mem[list[0].firstSector * 4096 + 16 + 72 * 10 + 5] ^= 0x10;
        CHECK(count(ring, list[0]) == 99, "one damaged record is stepped over");
        // reading a ride while it is still being written, and after the ring ran over the list
        ring.start(2);
        uint8_t rec[ride::RECORD];
        for (uint32_t i = 0; i < 16 * 5; i++) { ride::pack(rowAt(i, 4000), rec); ring.append(rec); }
        int n = ring.rides(list, 8);
        CHECK(n == 2 && count(ring, list[1]) == 80, "a ride being written can be read: %u so far", n == 2 ? unsigned(count(ring, list[1])) : 0u);
        ride::Ride old = list[0];
        for (uint32_t i = 0; i < PER * 7; i++) { ride::pack(rowAt(i, 4000), rec); ring.append(rec); }
        ring.stop();
        CHECK(count(ring, old) == 0, "a ride the ring has since run over reads as empty, not as somebody else's rows");
    }
    {   // too small to be a ring; not started
        FakeFlash flash(3);
        Ring ring(flash);
        uint8_t rec[ride::RECORD] = {};
        CHECK(!ring.begin() && !ring.ready() && !ring.append(rec) && ring.rides(list, 8) == 0, "three sectors is not a ring");
        FakeFlash ok(8);
        Ring idle(ok);
        idle.begin();
        CHECK(!idle.append(rec) && ok.writes == 0, "nothing is written outside a ride");
    }
    (void)buf;
}

// ------------------------------------------------------------------ the GPS receiver's I2C, against a pretend one

/** An LC76G's I2C side, seen from its pins: three addresses, 10 ms between transfers, a clock it may hold. */
struct PretendReceiver : lc76g::Pins {
    // how it behaves
    uint32_t stretchUs = 0;                    // holds the clock this long before answering its read address
    uint32_t room = 4096;
    int refuse = 0;                            // transfers it does not answer
    int nackAfter = -1;                        // stops acknowledging after this many bytes of the command
    bool dead = false, clockStuck = false;
    int dataHeld = 0;                          // clocks for which it holds the data line down, left over from something cut off

    // what happened
    std::string got;
    int commands = 0, transfers = 0, tooSoon = 0, badOrder = 0;
    uint64_t us = 0;

    bool mSda = true, mScl = true, sSda = true;
    uint64_t holdUntil = 0, lastStop = 0;
    enum { Idle, Address, Write, Read, Ignore } st = Idle;
    int bit = 0; uint8_t sh = 0, addr = 0; bool ack = false, first = true;
    std::vector<uint8_t> in, out; size_t outAt = 0;
    uint32_t expect = 0; bool roomAsked = false;

    bool lineSda() const { return mSda && sSda && dataHeld == 0; }
    bool lineScl() const { return mScl && !clockStuck && us >= holdUntil; }
    bool readSda() override { return lineSda(); }
    bool readScl() override { return lineScl(); }
    void waitUs(uint32_t n) override { us += n; }
    void sda(bool r) override {
        bool was = lineSda();
        mSda = r;
        if (!lineScl() || was == lineSda()) return;
        if (was) { st = Address; bit = 0; sh = 0; ack = false; transfers++; if (!first && us - lastStop < 10000) tooSoon++; }
        else { if (st == Write) finish(); st = Idle; sSda = true; lastStop = us; first = false; }
    }
    void scl(bool r) override {
        bool was = mScl;
        mScl = r;
        if (r && !was) rise();
        if (!r && was) fall();
    }
    void rise() {
        if (dataHeld > 0) dataHeld--;
        if ((st == Address || st == Write) && !ack && bit < 8) { sh = uint8_t(sh << 1 | (mSda ? 1 : 0)); bit++; }
        else if (st == Read && ack) { if (mSda) st = Ignore; }                  // the master has had enough
    }
    void fall() {
        if (st == Address || st == Write) {
            if (bit == 8 && !ack) { ack = true; sSda = !take(); return; }
            if (ack) {
                ack = false; bit = 0; sSda = true;
                if (st == Address) {
                    if (addr == 0) { st = Ignore; return; }
                    if (sh & 1) { st = Read; outAt = 0; holdUntil = us + stretchUs; put(); } else { st = Write; in.clear(); }
                }
                sh = 0;
            }
        } else if (st == Read) {
            if (ack) { ack = false; bit = 0; outAt++; put(); }
            else if (++bit == 8) { ack = true; sSda = true; }
            else put();
        }
    }
    void put() { uint8_t v = outAt < out.size() ? out[outAt] : 0xFF; sSda = v >> (7 - bit) & 1; }
    bool take() {
        if (st == Address) {
            addr = uint8_t(sh >> 1);
            bool read = sh & 1, mine = (addr == 0x50 && !read) || (addr == 0x54 && read && roomAsked) || (addr == 0x58 && !read && expect);
            if (dead || !mine) { addr = 0; return false; }
            if (refuse > 0) { refuse--; addr = 0; return false; }
            return true;
        }
        in.push_back(sh);
        return !(addr == 0x58 && nackAfter >= 0 && int(in.size()) > nackAfter);
    }
    static uint32_t word(const uint8_t* p) { return uint32_t(p[0]) | uint32_t(p[1]) << 8 | uint32_t(p[2]) << 16 | uint32_t(p[3]) << 24; }
    void finish() {
        if (in.empty()) return;
        if (addr == 0x50) {
            if (in.size() != 8) { badOrder++; return; }
            uint32_t a = word(&in[0]), b = word(&in[4]);
            if (a == 0xAA510004 && b == 4) { roomAsked = true; out.clear(); for (int i = 0; i < 4; i++) out.push_back(uint8_t(room >> (8 * i))); }
            else if (a == 0xAA531000 && roomAsked) expect = b;
            else badOrder++;
        } else if (addr == 0x58) {
            if (in.size() == expect && (nackAfter < 0)) { got.assign(in.begin(), in.end()); commands++; } else badOrder++;
            expect = 0;
        }
    }
};

static void testReceiverCommand() {
    using lc76g::Sent;
    std::string cmd = lc76g::TEN_A_SECOND;
    CHECK(cmd == sentence("PAIR050,100"), "the command's checksum");
    {
        PretendReceiver r;
        Sent s = lc76g::Mailbox(r).send(cmd.c_str());
        CHECK(s == Sent::Yes && r.got == cmd && r.commands == 1 && r.transfers == 4, "sent %d, got '%s', %d transfers", int(s), r.got.c_str(), r.transfers);
        CHECK(r.tooSoon == 0 && r.badOrder == 0 && r.us < 100000, "%d too close together, %d out of order, %u us", r.tooSoon, r.badOrder, unsigned(r.us));
        CHECK(r.lineSda() && r.lineScl(), "the bus is left free for the motion chip");
        CHECK(lc76g::Mailbox(r).send(cmd.c_str()) == Sent::Yes && r.commands == 2, "and it can be done again");
    }
    {
        PretendReceiver r;
        r.stretchUs = 200000;                  // sixteen times what the ESP32's own I2C would wait
        CHECK(lc76g::Mailbox(r).send(cmd.c_str()) == Sent::Yes && r.got == cmd, "a clock held for 200 ms is waited for");
        PretendReceiver busy;
        busy.refuse = 6;
        CHECK(lc76g::Mailbox(busy).send(cmd.c_str()) == Sent::Yes && busy.commands == 1 && busy.tooSoon == 0, "refused six times, then sent once");
        PretendReceiver held;
        held.dataHeld = 7;
        CHECK(lc76g::Mailbox(held).send(cmd.c_str()) == Sent::Yes && held.got == cmd, "a data line left low is clocked free");
    }
    {   // it always comes back, and says why
        PretendReceiver none;
        none.dead = true;
        CHECK(lc76g::Mailbox(none).send(cmd.c_str()) == Sent::NoAnswer && none.us < 1600000 && none.lineSda() && none.lineScl(), "nobody there: %u us", unsigned(none.us));
        PretendReceiver stuck;
        stuck.clockStuck = true;
        CHECK(lc76g::Mailbox(stuck).send(cmd.c_str()) == Sent::BusStuck && stuck.us < 1600000, "clock held for ever: %u us", unsigned(stuck.us));
        PretendReceiver low;
        low.dataHeld = 1000;
        CHECK(lc76g::Mailbox(low).send(cmd.c_str()) == Sent::BusStuck, "data held for ever");
        PretendReceiver slow;
        slow.stretchUs = 5000000;
        CHECK(lc76g::Mailbox(slow).send(cmd.c_str()) != Sent::Yes && slow.us < 1600000 && slow.commands == 0, "a clock held for five seconds: %u us", unsigned(slow.us));
        PretendReceiver full;
        full.room = 10;
        CHECK(lc76g::Mailbox(full).send(cmd.c_str()) == Sent::NoRoom && full.commands == 0, "no room");
        PretendReceiver junk;
        junk.room = 0xFFFFFFFF;
        CHECK(lc76g::Mailbox(junk).send(cmd.c_str()) == Sent::NoRoom && junk.commands == 0, "an answer of all ones is no answer");
        PretendReceiver half;
        half.nackAfter = 5;
        int before = half.transfers;
        CHECK(lc76g::Mailbox(half).send(cmd.c_str()) == Sent::CutShort && half.transfers - before == 4, "cut off in the middle: not sent a second time");
    }
}

/** Runs [secs] of a receiver giving a position every [everyMs]; returns how often the command was called for. */
static int runRate(lc76g::Rate& rate, uint32_t& now, uint32_t& positions, double secs, uint32_t& everyMs, bool obeys = false, uint32_t* gap = nullptr) {
    int sent = 0;
    uint32_t end = now + uint32_t(secs * 1000), next = now + everyMs, last = 0;
    for (; int32_t(now - end) < 0; now += 20) {
        if (everyMs && int32_t(now - next) >= 0) { positions++; next += everyMs; }
        if (rate.due(now, positions)) {
            if (sent && gap && now - last < *gap) *gap = now - last;
            last = now;
            sent++;
            if (obeys) { everyMs = 100; next = now + 100; }
        }
    }
    return sent;
}

static void testRate() {
    {
        lc76g::Rate rate;
        uint32_t now = 0xFFFFF000u, n = 0, every = 0;          // the box's clock comes round to nought during this
        CHECK(runRate(rate, now, n, 60, every) == 0, "a receiver not heard is not told anything");
        every = 1000;
        CHECK(runRate(rate, now, n, 600, every, true) == 1 && rate.hz10() >= 97 && rate.hz10() <= 103, "one command, and ten a second after it: %u", rate.hz10());
        every = 1000;                                          // it restarted, and is back at one
        CHECK(runRate(rate, now, n, 60, every, true) == 1 && rate.hz10() >= 97, "a receiver that restarted is told again");
        every = 0;
        CHECK(runRate(rate, now, n, 60, every) == 0 && rate.hz10() == 0, "gone quiet: left alone");
    }
    {
        lc76g::Rate rate;
        uint32_t now = 500, n = 0, every = 100;
        CHECK(runRate(rate, now, n, 600, every) == 0, "already at ten: a restarted box leaves it be");
    }
    {
        lc76g::Rate rate;
        uint32_t now = 500, n = 0, every = 1000, gap = 0xFFFFFFFF;
        CHECK(runRate(rate, now, n, 7200, every, false, &gap) == lc76g::Rate::MOST && gap >= 10000, "never obeys: five times in two hours, %u ms apart at least", gap);
        CHECK(rate.hz10() == 10, "one a second is what is shown: %u", rate.hz10());
    }
}

int main(int argc, char** argv) {
    if (argc > 1 && !std::strcmp(argv[1], "--gear-dump")) { gearDump(); return 0; }
    if (argc > 1 && !std::strcmp(argv[1], "--csv")) { csvDump(); return 0; }
    testBoardAndInputs();
    testNmea();
    testGear();
    testReceiverCommand();
    testRate();
    testAim();
    testBits();
    testRows();
    testRing();
    if (failures) { std::printf("extra: %d FAILED\n", failures); return 1; }
    std::printf("extra: board, inputs, GPS sentences, the GPS receiver's command, gear, AiM, serial bits, ride rows and the ring in flash. All passed.\n");
    return 0;
}
