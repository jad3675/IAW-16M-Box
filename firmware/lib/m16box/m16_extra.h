// What a rev D board has that rev B does not, as plain values: which parts answered at start-up,
// the GPS fix, the motion chip, the spare inputs and the supply reading. Nothing here touches the
// hardware, so it runs on a desk as it does on the ESP32.
//
// One firmware image serves both boards. It asks each part whether it is there and never goes by
// a revision letter, so a rev D with a part missing or dead still does everything else.
#pragma once
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>

namespace m16 {

namespace part {
constexpr uint16_t ADC2 = 0x0001;      // the second ADS1115, at 49h: only rev D has one, so it is also what says "rev D"
constexpr uint16_t MOTION = 0x0002;    // LSM6DS3 answered with its own name
constexpr uint16_t GPS = 0x0004;       // a sentence with a good checksum has arrived since start-up
constexpr uint16_t CARD = 0x0008;      // a card is in and could be opened
constexpr uint16_t CAN = 0x0010;       // the CAN controller started (listening only)
constexpr uint16_t FLASH_LOG = 0x0020; // there is flash beyond the first 4 MB to keep rides in
constexpr uint16_t CAN_HEARD = 0x0040; // a frame has been heard on the bus since start-up
}  // namespace part

/** What was found. Filled in as the parts answer; a part that answers later is added then. */
struct Board {
    uint16_t parts = 0;
    uint8_t flashMb = 0;
    bool revD() const { return parts & part::ADC2; }
    bool has(uint16_t p) const { return (parts & p) != 0; }

    /** "board=D flashmb=16 adc2=1 motion=1 gps=0 card=0 can=1 heard=0 ridelog=1", for @info and the tools. */
    size_t words(char* out, size_t cap) const {
        int n = snprintf(out, cap, "board=%c flashmb=%u adc2=%d motion=%d gps=%d card=%d can=%d heard=%d ridelog=%d", revD() ? 'D' : 'B',
                         unsigned(flashMb), has(part::ADC2), has(part::MOTION), has(part::GPS), has(part::CARD), has(part::CAN),
                         has(part::CAN_HEARD), has(part::FLASH_LOG));
        return n < 0 || size_t(n) >= cap ? 0 : size_t(n);
    }
};

/** The receiver's latest word on where the bike is. */
struct Fix {
    bool valid = false;         // the receiver says it has a position
    uint32_t atMs = 0;          // box clock when the sentence that carried it ended
    uint32_t count = 0;         // goes up with every position sentence, good fix or not
    int32_t lat1e7 = 0, lon1e7 = 0;
    uint16_t kmh100 = 0;        // road speed, 0.01 km/h
    uint16_t course10 = 0;      // 0.1 degree, from north
    uint8_t sats = 0;
    uint8_t hdop10 = 0;         // 0.1, 255 for anything larger
    int16_t altM = 0;
    uint32_t utc = 0;           // seconds since 2000-01-01 00:00 UTC, 0 while the date is not known
};

/** The motion chip's latest reading. Axes are the chip's own, as it sits on the board. */
struct Motion {
    bool valid = false;
    int16_t accelMg[3] = {0, 0, 0};       // thousandths of g
    int16_t gyroDps10[3] = {0, 0, 0};     // tenths of a degree a second
};

/** The spare inputs on the accessory plug, and the box's own supply. */
struct Spare {
    bool valid = false;         // the second ADC is answering
    int16_t ainMv[2] = {0, 0};  // at the plug, 0 to 5 V
    uint16_t thermMv = 0;       // at the thermistor pin: 3.3 V through 4.7 k, the sensor to ground
    uint16_t rail5Mv = 0;       // the 5 V output for sensors
    uint16_t supplyMv = 0;      // the 12 V rail after the reverse diode, 0 where the board cannot read it
    bool button = false;        // the plug's button input is pulled to ground
};

namespace extra {

constexpr uint32_t THERM_PULLUP_OHM = 4700, THERM_SUPPLY_MV = 3300;

// The second ADS1115: single ended, +-4.096 V, single shot, 475 a second, comparator off.
constexpr uint16_t ADC2_CONFIG[4] = {0xC3C3 /* AIN1 halved */, 0xD3C3 /* AIN2 halved */, 0xE3C3 /* thermistor */, 0xF3C3 /* 5 V halved */};

/** Millivolts at the plug from a conversion of channel 0 to 3. A count is 125 uV at the chip's pin. */
constexpr int32_t adc2Mv(int ch, int16_t raw) { return ch == 2 ? raw / 8 : raw / 4; }

/** The thermistor's resistance, or 0 when the input is open (nothing connected) or shorted. */
constexpr uint32_t thermOhm(uint16_t mv) {
    return mv < 20 || uint32_t(mv) + 60 >= THERM_SUPPLY_MV ? 0 : uint32_t(uint64_t(THERM_PULLUP_OHM) * mv / (THERM_SUPPLY_MV - mv));
}

/** The supply from the voltage at pin 36, which sees it through 100 k over 10 k. */
constexpr uint16_t supplyMv(uint32_t pinMv) { return uint16_t(pinMv * 11 > 65535 ? 65535 : pinMv * 11); }

// The motion chip, LSM6DS3TR-C, at +-8 g and +-1000 degrees a second.
constexpr uint8_t IMU_ADDRESS = 0x6A, IMU_WHO_AM_I = 0x0F, IMU_NAME = 0x6A;
constexpr uint8_t IMU_CTRL1_XL = 0x10, IMU_CTRL2_G = 0x11, IMU_CTRL3_C = 0x12, IMU_OUTX_L_G = 0x22;
constexpr uint8_t IMU_XL_104HZ_8G = 0x4C, IMU_G_104HZ_1000DPS = 0x48, IMU_BDU_AUTOINC = 0x44;

/** One reading from the twelve bytes at OUTX_L_G: gyro x, y, z then accelerometer x, y, z, low byte first. */
inline Motion motion(const uint8_t raw[12]) {
    Motion m;
    m.valid = true;
    for (int i = 0; i < 3; i++) {
        int16_t g = int16_t(uint16_t(raw[2 * i]) | uint16_t(raw[2 * i + 1]) << 8);
        int16_t a = int16_t(uint16_t(raw[6 + 2 * i]) | uint16_t(raw[7 + 2 * i]) << 8);
        m.gyroDps10[i] = int16_t(int32_t(g) * 35 / 100);        // 35 mdps a count
        m.accelMg[i] = int16_t(int32_t(a) * 244 / 1000);        // 0.244 mg a count
    }
    return m;
}

/** "2026-12-27T21:14:03Z" from seconds since 2000. Returns the length, or 0 if there is no room. */
inline size_t isoTime(uint32_t utc, char* out, size_t cap) {
    uint32_t days = utc / 86400, rem = utc % 86400;
    // days since 2000-03-01, then the usual walk through 400, 100, 4 and 1 year cycles
    int64_t z = int64_t(days) + 10957 + 719468;                 // days since 0000-03-01
    int64_t era = z / 146097;
    unsigned doe = unsigned(z - era * 146097);
    unsigned yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
    unsigned doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    unsigned mp = (5 * doy + 2) / 153;
    unsigned d = doy - (153 * mp + 2) / 5 + 1, m = mp < 10 ? mp + 3 : mp - 9;
    int y = int(yoe) + int(era) * 400 + (m <= 2 ? 1 : 0);
    if (cap < 21) return 0;
    const unsigned parts[6] = {unsigned(y) % 10000, m, d, unsigned(rem / 3600), unsigned(rem / 60 % 60), unsigned(rem % 60)};
    static const char AFTER[6] = {'-', '-', 'T', ':', ':', 'Z'};
    char* p = out;
    for (int i = 0; i < 6; i++) {
        if (i == 0) { *p++ = char('0' + parts[0] / 1000); *p++ = char('0' + parts[0] / 100 % 10); }
        *p++ = char('0' + parts[i] / 10 % 10);
        *p++ = char('0' + parts[i] % 10);
        *p++ = AFTER[i];
    }
    *p = 0;
    return size_t(p - out);
}

/** Whether a fix stamped at [fix.atMs] still describes where the bike is at [nowMs]. A receiver gone quiet says nothing. */
inline bool fixFresh(const Fix& fix, uint32_t nowMs) { return fix.valid && int32_t(nowMs - fix.atMs) < 2500; }

// ---- frames for a phone, a dash or the wifi page, beside the ECU's own (m16_proto.h, docs/link.md).
// An app that does not know them drops them. All fit the 20 bytes an unnegotiated BLE link carries.
namespace frame {
constexpr uint8_t BOARD = 0x09, GPS = 0x0A, MOTION = 0x0B, SPARE = 0x0C;
inline void put16(uint8_t* p, uint16_t v) { p[0] = uint8_t(v); p[1] = uint8_t(v >> 8); }
inline void put32(uint8_t* p, uint32_t v) { put16(p, uint16_t(v)); put16(p + 2, uint16_t(v >> 16)); }

/** What the ride log is doing. */
enum class Log : uint8_t { Off = 0, Card = 1, Flash = 2 };

/** Parts found, flash size, gearbox setting, ride log state and number, CAN speed and frames heard, rows the log had to drop. */
inline uint8_t board(const Board& b, uint8_t gearbox, uint8_t front, uint8_t rear, Log log, uint16_t ride, uint16_t canKbps, uint16_t canFrames,
                     uint8_t dropped, uint8_t out[20]) {
    out[0] = BOARD;
    put16(out + 1, b.parts);
    out[3] = b.flashMb; out[4] = gearbox; out[5] = front; out[6] = rear; out[7] = uint8_t(log);
    put16(out + 8, ride); put16(out + 10, canKbps); put16(out + 12, canFrames);
    out[14] = dropped;
    return 15;
}
/** A fix as it arrives, with the gear worked out from it. Bit 0 of the flags: the receiver has a position. */
inline uint8_t gps(const Fix& f, uint8_t gear, uint8_t out[20]) {
    out[0] = GPS;
    out[1] = f.valid ? 1 : 0;
    put32(out + 2, uint32_t(f.lat1e7)); put32(out + 6, uint32_t(f.lon1e7));
    put16(out + 10, f.kmh100); put16(out + 12, f.course10);
    out[14] = f.sats; out[15] = f.hdop10; out[16] = gear;
    put16(out + 17, uint16_t(f.altM));
    return 19;
}
inline uint8_t motion(const Motion& m, uint8_t out[20]) {
    out[0] = MOTION;
    for (int i = 0; i < 3; i++) { put16(out + 1 + 2 * i, uint16_t(m.accelMg[i])); put16(out + 7 + 2 * i, uint16_t(m.gyroDps10[i])); }
    return 13;
}
/** Bit 0 of the flags: the spare inputs are being read. Bit 1: the button is down. */
inline uint8_t spare(const Spare& s, uint8_t out[20]) {
    out[0] = SPARE;
    out[1] = uint8_t((s.valid ? 1 : 0) | (s.button ? 2 : 0));
    put16(out + 2, uint16_t(s.ainMv[0])); put16(out + 4, uint16_t(s.ainMv[1]));
    put16(out + 6, s.thermMv); put16(out + 8, s.rail5Mv); put16(out + 10, s.supplyMv);
    return 12;
}
}  // namespace frame

/** Seconds since 2000 from a date and time of day, or 0 for a date that is not one. */
inline uint32_t utcFrom(unsigned year, unsigned month, unsigned day, unsigned hour, unsigned minute, unsigned second) {
    if (year < 2000 || year > 2099 || month < 1 || month > 12 || day < 1 || day > 31 || hour > 23 || minute > 59 || second > 60) return 0;
    int y = int(year) - (month <= 2 ? 1 : 0);
    int era = y / 400;
    unsigned yoe = unsigned(y - era * 400);
    unsigned doy = (153 * (month > 2 ? month - 3 : month + 9) + 2) / 5 + day - 1;
    unsigned doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
    int64_t days = int64_t(era) * 146097 + int64_t(doe) - 719468 - 10957;
    return days < 0 ? 0 : uint32_t(days * 86400 + hour * 3600 + minute * 60 + second);
}

}  // namespace extra
}  // namespace m16
