// The GPS receiver's sentences (NMEA 0183), as far as the box needs them: RMC for position, speed,
// course, date and time, GGA for satellites in use, precision and height. Any talker (GP, GN, GA,
// BD...) is taken. A sentence with a wrong or missing checksum is dropped whole.
#pragma once
#include <stdint.h>
#include <string.h>
#include "m16_extra.h"

namespace m16 {

class Nmea {
public:
    enum class Got : uint8_t { Nothing, Position, Detail, Other };

    /** Sentences with a good checksum, and ones dropped for a bad one, since the start. */
    uint32_t good = 0, bad = 0;
    Fix fix;

    /**
     * Takes one character from the receiver. Returns Position when it completed an RMC (fix has a
     * new count, and a new position if the receiver had one), Detail for a GGA, Other for any other
     * sound sentence. [nowMs] is the box's clock and becomes the fix's stamp.
     */
    Got feed(char c, uint32_t nowMs) {
        if (c == '$') { n_ = 0; open_ = true; return Got::Nothing; }
        if (!open_) return Got::Nothing;
        if (c == '\r') return Got::Nothing;
        if (c != '\n') {
            if (n_ < sizeof line_ - 1) line_[n_++] = c; else open_ = false;      // too long to be one of ours
            return Got::Nothing;
        }
        open_ = false;
        line_[n_] = 0;
        return sentence(nowMs);
    }

private:
    char line_[104];
    size_t n_ = 0;
    bool open_ = false;

    static int hex(char c) { return c >= '0' && c <= '9' ? c - '0' : c >= 'A' && c <= 'F' ? c - 'A' + 10 : c >= 'a' && c <= 'f' ? c - 'a' + 10 : -1; }

    /** A decimal number as an integer with [places] places kept: "12.3456", 2 gives 1234. False if it is not a number. */
    static bool scaled(const char* s, int places, int64_t& out) {
        if (!*s) return false;
        bool neg = *s == '-';
        if (neg) s++;
        int64_t v = 0;
        int digits = 0;
        for (; *s >= '0' && *s <= '9'; s++, digits++) { if (v > 100000000000LL) return false; v = v * 10 + (*s - '0'); }
        int kept = 0;
        if (*s == '.') {
            for (s++; *s >= '0' && *s <= '9'; s++, digits++) if (kept < places) { v = v * 10 + (*s - '0'); kept++; }
        }
        if (*s || digits == 0) return false;
        for (; kept < places; kept++) v *= 10;
        out = neg ? -v : v;
        return true;
    }

    /** "ddmm.mmmm" or "dddmm.mmmm" with its N, S, E or W, as ten-millionths of a degree. */
    static bool angle(const char* s, const char* hemi, int degDigits, int32_t& out) {
        for (int i = 0; i < degDigits + 2; i++) if (s[i] < '0' || s[i] > '9') return false;
        int deg = 0;
        for (int i = 0; i < degDigits; i++) deg = deg * 10 + (s[i] - '0');
        int64_t min1e6;
        if (!scaled(s + degDigits, 6, min1e6) || min1e6 >= 60000000 || deg > (degDigits == 2 ? 90 : 180)) return false;
        int64_t v = int64_t(deg) * 10000000 + (min1e6 * 10 + 30) / 60;
        if (*hemi == 'S' || *hemi == 'W') v = -v; else if (*hemi != 'N' && *hemi != 'E') return false;
        out = int32_t(v);
        return true;
    }

    Got sentence(uint32_t nowMs) {
        char* star = strrchr(line_, '*');
        if (!star || hex(star[1]) < 0 || hex(star[2]) < 0 || star[3]) { bad++; return Got::Nothing; }
        uint8_t sum = 0;
        for (const char* p = line_; p < star; p++) sum ^= uint8_t(*p);
        if (sum != uint8_t(hex(star[1]) << 4 | hex(star[2]))) { bad++; return Got::Nothing; }
        good++;
        *star = 0;

        const char* f[20];
        int nf = 0;
        f[nf++] = line_;
        for (char* p = line_; *p && nf < 20; p++) if (*p == ',') { *p = 0; f[nf++] = p + 1; }
        if (strlen(f[0]) != 5) return Got::Other;
        const char* kind = f[0] + 2;

        if (!strcmp(kind, "RMC") && nf >= 10) {
            // 1 time, 2 A or V, 3 4 latitude, 5 6 longitude, 7 knots, 8 course, 9 ddmmyy
            fix.count++;
            fix.atMs = nowMs;
            int32_t lat, lon;
            int64_t knots1000 = 0, course10 = 0;
            bool ok = f[2][0] == 'A' && angle(f[3], f[4], 2, lat) && angle(f[5], f[6], 3, lon) && scaled(f[7], 3, knots1000) && knots1000 >= 0;
            fix.valid = ok;
            if (ok) {
                fix.lat1e7 = lat;
                fix.lon1e7 = lon;
                int64_t kmh100 = (knots1000 * 1852 + 5000) / 10000;
                fix.kmh100 = uint16_t(kmh100 > 65535 ? 65535 : kmh100);
                if (scaled(f[8], 1, course10) && course10 >= 0 && course10 < 3600) fix.course10 = uint16_t(course10);   // empty when standing still
            }
            // the clock is worth having with or without a position
            const char* t = f[1];
            const char* d = f[9];
            bool digits = strlen(d) == 6 && strlen(t) >= 6;
            for (int i = 0; digits && i < 6; i++) digits = d[i] >= '0' && d[i] <= '9' && t[i] >= '0' && t[i] <= '9';
            if (digits) {
                auto two = [](const char* s) { return unsigned((s[0] - '0') * 10 + (s[1] - '0')); };
                // The year is two digits. A receiver with no idea of the date says 80 (1980) or a low number,
                // so only years from when this was written to 2079 are believed.
                unsigned year = two(d + 4);
                uint32_t utc = year >= 26 && year <= 79 ? extra::utcFrom(2000 + year, two(d + 2), two(d), two(t), two(t + 2), two(t + 4)) : 0;
                if (utc) fix.utc = utc;
            }
            return Got::Position;
        }
        if (!strcmp(kind, "GGA") && nf >= 10) {
            // 6 quality, 7 satellites in use, 8 HDOP, 9 height above sea level
            int64_t sats = 0, hdop10 = 0, alt = 0;
            if (scaled(f[7], 0, sats) && sats >= 0) fix.sats = uint8_t(sats > 255 ? 255 : sats);
            if (scaled(f[8], 1, hdop10) && hdop10 >= 0) fix.hdop10 = uint8_t(hdop10 > 255 ? 255 : hdop10);
            if (scaled(f[9], 0, alt) && alt > -1000 && alt < 30000) fix.altM = int16_t(alt);
            return Got::Detail;
        }
        return Got::Other;
    }
};

}  // namespace m16
