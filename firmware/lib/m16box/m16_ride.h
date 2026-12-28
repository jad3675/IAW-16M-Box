// A ride as the box keeps it: one row for every ECU sample, with whatever else the box knew at
// that moment (GPS, motion, wideband, spare inputs, supply, gear).
//
// On a card a ride is a CSV file in the app's own column names, so it opens in the log viewer as
// it is. In the box's own flash it is fixed 72-byte records in a ring of 4 kB sectors, written a
// few at a time, and turned into the same CSV when it is downloaded or copied to a card.
//
// The key going off is the only warning the box gets, which is none. So nothing here needs
// closing: every record carries its own check, a ride is whatever sound records its sectors
// hold, and a record cut off half written is simply not there.
#pragma once
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "m16_extra.h"
#include "m16_scale.h"

namespace m16 {
namespace ride {

/** One sample and what went with it. */
struct Row {
    uint32_t timeMs = 0;        // since the ride began
    Snapshot ecu;
    uint8_t gear = 0;           // 1 to 6, 0 unknown
    bool fixNew = false;        // a new fix arrived with this row
    Fix fix;
    Motion motion;
    Spare spare;
};

constexpr size_t RECORD = 72;
constexpr uint8_t TAG = 0xA5;
namespace flag {
constexpr uint8_t FIX = 0x01, FIX_NEW = 0x02, MOTION = 0x04, WB1 = 0x08, WB2 = 0x10, SPARE = 0x20, BUTTON = 0x40;
}

/** CRC-16/CCITT-FALSE. */
inline uint16_t crc16(const uint8_t* p, size_t n) {
    uint16_t c = 0xFFFF;
    for (size_t i = 0; i < n; i++) {
        c ^= uint16_t(p[i]) << 8;
        for (int b = 0; b < 8; b++) c = c & 0x8000 ? uint16_t(c << 1 ^ 0x1021) : uint16_t(c << 1);
    }
    return c;
}

namespace detail {
inline void put16(uint8_t* p, uint16_t v) { p[0] = uint8_t(v); p[1] = uint8_t(v >> 8); }
inline void put32(uint8_t* p, uint32_t v) { put16(p, uint16_t(v)); put16(p + 2, uint16_t(v >> 16)); }
inline uint16_t get16(const uint8_t* p) { return uint16_t(p[0] | p[1] << 8); }
inline uint32_t get32(const uint8_t* p) { return uint32_t(get16(p)) | uint32_t(get16(p + 2)) << 16; }
}  // namespace detail

inline void pack(const Row& r, uint8_t out[RECORD]) {
    using namespace detail;
    memset(out, 0, RECORD);
    out[0] = TAG;
    out[1] = uint8_t((r.fix.valid ? flag::FIX : 0) | (r.fixNew ? flag::FIX_NEW : 0) | (r.motion.valid ? flag::MOTION : 0) |
                     (r.ecu.analogValid & 1 ? flag::WB1 : 0) | (r.ecu.analogValid & 2 ? flag::WB2 : 0) |
                     (r.spare.valid ? flag::SPARE : 0) | (r.spare.button ? flag::BUTTON : 0));
    put32(out + 2, r.timeMs);
    put16(out + 6, r.ecu.revWord);
    put16(out + 8, r.ecu.injWord);
    out[10] = r.ecu.tps; out[11] = r.ecu.advance; out[12] = r.ecu.water; out[13] = r.ecu.air;
    out[14] = r.ecu.baro; out[15] = r.ecu.battery; out[16] = r.ecu.fgstat; out[17] = r.gear;
    put16(out + 18, uint16_t(r.ecu.mv[0])); put16(out + 20, uint16_t(r.ecu.mv[1]));
    put16(out + 22, r.ecu.lambda1000[0]); put16(out + 24, r.ecu.lambda1000[1]);
    put32(out + 26, uint32_t(r.fix.lat1e7)); put32(out + 30, uint32_t(r.fix.lon1e7));
    put16(out + 34, r.fix.kmh100); put16(out + 36, r.fix.course10);
    out[38] = r.fix.sats; out[39] = r.fix.hdop10;
    put16(out + 40, uint16_t(r.fix.altM));
    put32(out + 42, r.fix.utc);
    for (int i = 0; i < 3; i++) { put16(out + 46 + 2 * i, uint16_t(r.motion.accelMg[i])); put16(out + 52 + 2 * i, uint16_t(r.motion.gyroDps10[i])); }
    put16(out + 58, uint16_t(r.spare.ainMv[0])); put16(out + 60, uint16_t(r.spare.ainMv[1]));
    put16(out + 62, r.spare.thermMv); put16(out + 64, r.spare.rail5Mv); put16(out + 66, r.spare.supplyMv);
    put16(out + 70, crc16(out, 70));
}

/** False for anything that is not a whole, sound record. */
inline bool unpack(const uint8_t in[RECORD], Row& r) {
    using namespace detail;
    if (in[0] != TAG || get16(in + 70) != crc16(in, 70)) return false;
    r = Row();
    uint8_t f = in[1];
    r.timeMs = get32(in + 2);
    r.ecu.polling = true;
    r.ecu.stampUs = uint64_t(r.timeMs) * 1000;
    r.ecu.revWord = get16(in + 6);
    r.ecu.injWord = get16(in + 8);
    r.ecu.tps = in[10]; r.ecu.advance = in[11]; r.ecu.water = in[12]; r.ecu.air = in[13];
    r.ecu.baro = in[14]; r.ecu.battery = in[15]; r.ecu.fgstat = in[16]; r.gear = in[17];
    r.ecu.analogValid = uint8_t((f & flag::WB1 ? 1 : 0) | (f & flag::WB2 ? 2 : 0));
    r.ecu.mv[0] = int16_t(get16(in + 18)); r.ecu.mv[1] = int16_t(get16(in + 20));
    r.ecu.lambda1000[0] = get16(in + 22); r.ecu.lambda1000[1] = get16(in + 24);
    r.fix.valid = f & flag::FIX;
    r.fixNew = f & flag::FIX_NEW;
    r.fix.lat1e7 = int32_t(get32(in + 26)); r.fix.lon1e7 = int32_t(get32(in + 30));
    r.fix.kmh100 = get16(in + 34); r.fix.course10 = get16(in + 36);
    r.fix.sats = in[38]; r.fix.hdop10 = in[39];
    r.fix.altM = int16_t(get16(in + 40));
    r.fix.utc = get32(in + 42);
    r.motion.valid = f & flag::MOTION;
    for (int i = 0; i < 3; i++) { r.motion.accelMg[i] = int16_t(get16(in + 46 + 2 * i)); r.motion.gyroDps10[i] = int16_t(get16(in + 52 + 2 * i)); }
    r.spare.valid = f & flag::SPARE;
    r.spare.button = f & flag::BUTTON;
    r.spare.ainMv[0] = int16_t(get16(in + 58)); r.spare.ainMv[1] = int16_t(get16(in + 60));
    r.spare.thermMv = get16(in + 62); r.spare.rail5Mv = get16(in + 64); r.spare.supplyMv = get16(in + 66);
    return true;
}

// The app's column names for what both record, in the app's order; the box's own after them.
// The viewer finds columns by name and leaves alone the ones it does not know.
constexpr const char* COLUMNS =
    "time_s,rpm,tps_raw,tps_deg,inj_ms,advance_deg,water_c,air_c,baro_mmhg,battery_v,fgstat_hex,"
    "gps_kmh,rpm_per_kmh,gps_lat,gps_lon,accel_x,accel_y,accel_z,lambda_1,lambda_2,wb1_v,wb2_v,gear,"
    "gps_time,gps_sats,gps_hdop,gps_course,gps_alt_m,gyro_x,gyro_y,gyro_z,ain1_v,ain2_v,temp_ohm,sensor_5v,supply_v,marker";
constexpr size_t LINE_CAP = 400;

namespace detail {
/** Appends formatted text, keeping count. Past the end it writes nothing and the count says so. */
struct Out {
    char* p;
    size_t cap, n = 0;
    template <class... A>
    void add(const char* fmt, A... a) {
        if (n >= cap) return;
        int m = snprintf(p + n, cap - n, fmt, a...);
        n = m < 0 || size_t(m) >= cap - n ? cap : n + size_t(m);
    }
    void text(const char* t) { add("%s", t); }
    void comma() { text(","); }
    /** A whole number of thousandths (or tenths, hundredths) as a decimal, sign and all. */
    void fixed(int32_t v, int places) {
        static const int32_t POW[] = {1, 10, 100, 1000, 10000, 100000, 1000000, 10000000};
        uint32_t a = v < 0 ? uint32_t(-(int64_t(v))) : uint32_t(v);
        add("%s%u.%0*u", v < 0 ? "-" : "", unsigned(a / uint32_t(POW[places])), places, unsigned(a % uint32_t(POW[places])));
    }
};
}  // namespace detail

/** One row as a CSV line without its line ending. Returns the length, or 0 if it does not fit. */
inline size_t line(const Row& r, char* out, size_t cap) {
    detail::Out o{out, cap};
    const Snapshot& s = r.ecu;
    uint16_t rpm = scale::rpm(s.revWord);
    o.fixed(int32_t(r.timeMs), 3); o.comma();
    o.add("%u,%u,", unsigned(rpm), unsigned(s.tps));
    o.fixed(scale::throttleTenthsDeg(s.tps), 1); o.comma();
    o.fixed(int32_t(scale::injectorUs(s.injWord)), 3); o.comma();
    o.fixed(scale::advanceTenths(s.advance), 1); o.comma();
    o.add("%d,%d,%u,", int(scale::tempC(s.water)), int(scale::tempC(s.air)), unsigned(scale::baroMmHg(s.baro)));
    o.fixed(scale::batteryMv(s.battery) / 10, 2); o.comma();
    o.add("%02X,", unsigned(s.fgstat));
    // GPS: speed, ratio, position
    if (r.fix.valid) {
        o.fixed(int32_t((r.fix.kmh100 + 5) / 10), 1); o.comma();
        if (r.fix.kmh100 >= 1000 && rpm > 0) o.fixed(int32_t((uint32_t(rpm) * 1000 + r.fix.kmh100 / 2) / r.fix.kmh100), 1);   // as the app: from 10 km/h up
        o.comma();
        o.fixed(r.fix.lat1e7 / 10, 6); o.comma();
        o.fixed(r.fix.lon1e7 / 10, 6); o.comma();
    } else o.text(",,,,");
    // acceleration in m/s2, as a phone gives it
    for (int i = 0; i < 3; i++) {
        if (r.motion.valid) o.fixed(int32_t(int64_t(r.motion.accelMg[i]) * 980665 / 1000000), 2);
        o.comma();
    }
    for (int ch = 0; ch < 2; ch++) {
        if ((s.analogValid >> ch & 1) && s.lambda1000[ch]) o.fixed(s.lambda1000[ch], 3);
        o.comma();
    }
    for (int ch = 0; ch < 2; ch++) {
        if (s.analogValid >> ch & 1) o.fixed(s.mv[ch], 3);
        o.comma();
    }
    if (r.gear) o.add("%u", unsigned(r.gear));
    o.comma();
    // the box's own columns
    if (r.fixNew && r.fix.utc) {
        char t[24];
        if (extra::isoTime(r.fix.utc, t, sizeof t)) o.add("%s", t);
    }
    o.comma();
    if (r.fix.valid) {
        o.add("%u,", unsigned(r.fix.sats));
        o.fixed(r.fix.hdop10, 1); o.comma();
        o.fixed(r.fix.course10, 1); o.comma();
        o.add("%d,", int(r.fix.altM));
    } else o.text(",,,,");
    for (int i = 0; i < 3; i++) {
        if (r.motion.valid) o.fixed(r.motion.gyroDps10[i], 1);
        o.comma();
    }
    if (r.spare.valid) {
        o.fixed(r.spare.ainMv[0], 3); o.comma();
        o.fixed(r.spare.ainMv[1], 3); o.comma();
        uint32_t ohm = extra::thermOhm(r.spare.thermMv);
        if (ohm) o.add("%u", unsigned(ohm));
        o.comma();
        o.fixed(r.spare.rail5Mv, 3); o.comma();
    } else o.text(",,,,");
    if (r.spare.supplyMv) o.fixed(r.spare.supplyMv / 10, 2);
    o.comma();
    if (r.spare.button) o.text("1");
    return o.n >= cap ? 0 : o.n;
}

// ------------------------------------------------------------ the ring in flash

/** A stretch of flash, addressed from its own start. Writing can only clear bits; erasing sets a whole sector. */
struct Flash {
    static constexpr uint32_t SECTOR = 4096;
    virtual uint32_t size() = 0;                                   // bytes, a whole number of sectors
    virtual bool read(uint32_t at, uint8_t* out, uint32_t n) = 0;
    virtual bool write(uint32_t at, const uint8_t* in, uint32_t n) = 0;
    virtual bool erase(uint32_t at) = 0;                           // the sector starting here
    virtual ~Flash() {}
};

struct Ride {
    uint32_t id = 0;
    uint32_t firstSector = 0, sectors = 0;
    uint32_t lastSeq = 0;       // the newest sector's serial number: a ride is "copied" once this is not above the mark
};

/**
 * Rides in a ring of sectors. Each sector starts with a 16-byte header (mark, ride number, a
 * serial number that only goes up, a check) and holds 56 records. A new sector is erased only if
 * it is not blank already. The oldest ride is what the ring runs over when it comes round.
 */
class Ring {
public:
    static constexpr uint32_t HEADER = 16, PER_SECTOR = (Flash::SECTOR - HEADER) / RECORD, MAGIC = 0x524D3631;   // "16MR"
    static constexpr uint32_t CHUNK = 16;                          // records gathered before a write: half a second's worth

    explicit Ring(Flash& flash) : flash_(flash) {}

    /** Reads every sector's header to find where the ring stands. False if there is no room for one. */
    bool begin() {
        sectors_ = flash_.size() / Flash::SECTOR;
        ready_ = false;
        if (sectors_ < 4) return false;
        uint32_t bestSeq = 0, bestAt = 0;
        bool any = false;
        maxRide_ = 0;
        for (uint32_t i = 0; i < sectors_; i++) {
            Head h;
            if (!head(i, h)) continue;
            if (h.ride > maxRide_) maxRide_ = h.ride;
            if (!any || h.seq > bestSeq) { bestSeq = h.seq; bestAt = i; any = true; }
        }
        next_ = any ? (bestAt + 1) % sectors_ : 0;
        seq_ = any ? bestSeq + 1 : 1;
        open_ = false;
        pending_ = 0;
        ready_ = true;
        return true;
    }

    bool ready() const { return ready_; }
    uint32_t sectors() const { return sectors_; }
    /** The highest ride number in the ring, 0 if it is empty. */
    uint32_t maxRide() const { return maxRide_; }
    /** The serial number the next sector written will carry. */
    uint32_t seq() const { return seq_; }
    /** Sectors written and writes that failed since begin(), for the bench. */
    uint32_t written = 0, failed = 0;

    /** Starts a ride. Its first record opens a fresh sector. */
    void start(uint32_t id) {
        flush();
        ride_ = id;
        if (id > maxRide_) maxRide_ = id;
        open_ = false;
        riding_ = true;
    }
    void stop() { flush(); riding_ = false; open_ = false; }
    bool riding() const { return riding_; }

    /** Takes one record. It is in flash after at most CHUNK more, or after flush(). */
    bool append(const uint8_t rec[RECORD]) {
        if (!ready_ || !riding_) return false;
        memcpy(buf_ + pending_ * RECORD, rec, RECORD);
        return ++pending_ < CHUNK || flush();
    }

    bool flush() {
        if (!ready_) return false;
        bool ok = true;
        uint32_t done = 0;
        while (done < pending_ && ok) {
            if (!open_ || slot_ >= PER_SECTOR) ok = openSector();
            if (!ok) break;
            uint32_t n = pending_ - done;
            if (n > PER_SECTOR - slot_) n = PER_SECTOR - slot_;
            ok = flash_.write(at_ * Flash::SECTOR + HEADER + slot_ * RECORD, buf_ + done * RECORD, n * RECORD);
            slot_ += n;
            done += n;
        }
        pending_ = 0;                                              // what could not be written is let go: the ride goes on
        if (!ok) failed++;
        return ok;
    }

    /**
     * The rides in the ring, oldest first, leaving out any whose newest sector is not above
     * [copiedThrough] (those have been copied to a card). Returns how many, at most [cap]: the
     * newest of them, or with [oldest] the oldest.
     */
    int rides(Ride* out, int cap, uint32_t copiedThrough = 0, bool oldest = false) {
        if (!ready_ || cap <= 0) return 0;
        int n = 0;
        bool running = false;
        Ride cur;
        auto close = [&] {
            if (!running) return;
            running = false;
            if (cur.lastSeq <= copiedThrough) return;
            if (n == cap) {
                if (oldest) return;
                memmove(out, out + 1, sizeof(Ride) * size_t(cap - 1));
                n--;
            }
            out[n++] = cur;
        };
        uint32_t lastSeq = 0;
        for (uint32_t k = 0; k < sectors_; k++) {                  // from the oldest sector round to the newest
            uint32_t i = (next_ + k) % sectors_;
            Head h;
            bool ok = head(i, h);
            if (running && (!ok || h.ride != cur.id || h.seq != lastSeq + 1)) close();
            if (!ok) continue;
            if (!running) { cur = Ride(); cur.id = h.ride; cur.firstSector = i; running = true; }
            cur.sectors++;
            cur.lastSeq = lastSeq = h.seq;
        }
        close();
        return n;
    }

    /** Reads a ride back, a record at a time. Needs a sector's worth of memory of the caller's. */
    class Reader {
    public:
        Reader(Ring& ring, const Ride& ride, uint8_t* sectorBuf) : ring_(ring), ride_(ride), buf_(sectorBuf) {}
        /** The next sound record, or false at the end of the ride. */
        bool next(Row& row) {
            for (;;) {
                if (slot_ >= PER_SECTOR || !loaded_) {
                    if (loaded_) sector_++;
                    if (sector_ >= ride_.sectors) return false;
                    uint32_t i = (ride_.firstSector + sector_) % ring_.sectors_;
                    Head h;
                    // run over since the list was made: that is the end of what is left of this ride
                    if (!ring_.head(i, h) || h.ride != ride_.id) return false;
                    if (!ring_.flash_.read(i * Flash::SECTOR, buf_, Flash::SECTOR)) return false;
                    loaded_ = true;
                    slot_ = 0;
                }
                const uint8_t* rec = buf_ + HEADER + slot_++ * RECORD;
                if (rec[0] == 0xFF) { slot_ = PER_SECTOR; continue; }   // blank from here on in this sector
                if (unpack(rec, row)) return true;                      // a damaged record is stepped over
            }
        }
    private:
        Ring& ring_;
        const Ride ride_;
        uint8_t* buf_;
        uint32_t sector_ = 0, slot_ = 0;
        bool loaded_ = false;
    };

private:
    struct Head { uint32_t ride, seq; };

    Flash& flash_;
    uint32_t sectors_ = 0, next_ = 0, seq_ = 1, maxRide_ = 0;
    uint32_t ride_ = 0, at_ = 0, slot_ = 0, pending_ = 0;
    bool ready_ = false, riding_ = false, open_ = false;
    uint8_t buf_[CHUNK * RECORD];

    bool head(uint32_t sector, Head& h) {
        uint8_t b[HEADER];
        if (!flash_.read(sector * Flash::SECTOR, b, HEADER)) return false;
        if (detail::get32(b) != MAGIC || detail::get16(b + 14) != crc16(b, 14)) return false;
        h.ride = detail::get32(b + 4);
        h.seq = detail::get32(b + 8);
        return true;
    }

    bool blank(uint32_t sector) {
        uint8_t b[256];
        for (uint32_t off = 0; off < Flash::SECTOR; off += sizeof b) {
            if (!flash_.read(sector * Flash::SECTOR + off, b, sizeof b)) return false;
            for (uint8_t v : b) if (v != 0xFF) return false;
        }
        return true;
    }

    bool openSector() {
        at_ = next_;
        next_ = (next_ + 1) % sectors_;
        open_ = false;
        if (!blank(at_) && !flash_.erase(at_ * Flash::SECTOR)) return false;
        uint8_t b[HEADER];
        memset(b, 0, sizeof b);
        detail::put32(b, MAGIC);
        detail::put32(b + 4, ride_);
        detail::put32(b + 8, seq_);
        b[12] = 1;                                                 // layout version
        detail::put16(b + 14, crc16(b, 14));
        if (!flash_.write(at_ * Flash::SECTOR, b, HEADER)) return false;
        seq_++;
        slot_ = 0;
        open_ = true;
        written++;
        return true;
    }
};

}  // namespace ride
}  // namespace m16
