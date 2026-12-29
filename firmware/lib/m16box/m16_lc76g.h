// Telling the GPS receiver (Quectel LC76G) to report ten times a second. Its sentences are read
// from its serial output; a command can only reach it over I2C, because its serial input goes to
// a test pad on rev D. Nothing is ever read from it over I2C but four bytes of free space.
//
// Where this comes from:
//   Quectel, LC26G (AB)&LC76G Series I2C Application Note 1.0: the three addresses, the words,
//     at least 10 ms between transfers, a refused transfer tried again up to 20 times.
//   Quectel, GNSS Protocol Specification 1.1.2: $PAIR050 and what is sent above one fix a second.
//   Other people's boards: the clock held low for up to 200 ms; a second $PAIR050 soon after one
//     that took effect restarts the receiver; very many commands (about 88) have upset one.
//
// The I2C here is done by hand, a pin at a time. The ESP32's I2C hardware gives up on a clock held
// low for more than 13 ms, which could leave a command half sent.
//
// No hardware in this file: the pins and the clock are the caller's. Tested on a desk against a
// pretend receiver (host/extra_test.cpp). Not yet tried on a real one.
#pragma once
#include <stdint.h>
#include <string.h>

namespace m16 {
namespace lc76g {

/** Two open-drain lines and a clock. true lets a line go, for its pull-up to raise; false pulls it down. */
struct Pins {
    virtual void sda(bool release) = 0;
    virtual void scl(bool release) = 0;
    virtual bool readSda() = 0;
    virtual bool readScl() = 0;
    virtual void waitUs(uint32_t us) = 0;      // 1000 or more may let other tasks run
    virtual ~Pins() = default;
};

constexpr uint8_t ADDR_CONFIG = 0x50, ADDR_READ = 0x54, ADDR_WRITE = 0x58;
constexpr uint32_t GAP_US = 12000;             // the application note asks for 10 ms between transfers
constexpr uint32_t STRETCH_US = 300000;        // the longest the receiver is waited for at one bit
constexpr int TRIES = 20;                      // as Quectel's sample code

/** 100 ms between fixes: ten a second, the most an LC76G (AB) does. Not saved in the receiver. */
constexpr char TEN_A_SECOND[] = "$PAIR050,100*22\r\n";

enum class Sent : uint8_t { Yes = 0, BusStuck = 1, NoAnswer = 2, NoRoom = 3, CutShort = 4 };

class Mailbox {
public:
    explicit Mailbox(Pins& p) : p_(p) {}

    /**
     * Sends one command: asks how much room there is, says how much is coming, sends it. A step
     * the receiver refuses at its address is tried again, since nothing has happened yet. One that
     * breaks off in the middle of the command is not: it may have been taken, and sending it twice
     * is what restarts the receiver. Takes about 50 ms, and never more than about a second and a half.
     */
    Sent send(const char* command) {
        spent_ = 0;
        if (!freeBus()) return Sent::BusStuck;
        const uint32_t len = uint32_t(strlen(command));
        uint8_t room[4], ask[8], tell[8];
        words(ask, 0xAA510004, 4);
        words(tell, 0xAA531000, len);
        Sent s = write(ADDR_CONFIG, ask, 8);
        if (s != Sent::Yes) return s;
        s = read(ADDR_READ, room, 4);
        if (s != Sent::Yes) return s;
        uint32_t space = uint32_t(room[0]) | uint32_t(room[1]) << 8 | uint32_t(room[2]) << 16 | uint32_t(room[3]) << 24;
        if (space < len || space > 65536) return Sent::NoRoom;      // more than any buffer it has: not an answer
        s = write(ADDR_CONFIG, tell, 8);
        if (s != Sent::Yes) return s;
        return write(ADDR_WRITE, reinterpret_cast<const uint8_t*>(command), len);
    }

private:
    static constexpr uint32_t HALF_US = 5, LIMIT_US = 1200000;
    Pins& p_;
    uint32_t spent_ = 0;                       // all waiting done for this command

    static void words(uint8_t out[8], uint32_t a, uint32_t b) {
        for (int i = 0; i < 4; i++) { out[i] = uint8_t(a >> (8 * i)); out[4 + i] = uint8_t(b >> (8 * i)); }
    }
    void wait(uint32_t us) { p_.waitUs(us); spent_ += us; }

    /** Lets the clock go and waits for it to be up: the receiver may be holding it. */
    bool clockUp() {
        p_.scl(true);
        for (uint32_t held = 0; !p_.readScl();) {
            uint32_t step = held < 500 ? 5 : 1000;                  // short waits first, then let others run
            if (held >= STRETCH_US || spent_ >= LIMIT_US) return false;
            wait(step);
            held += step;
        }
        wait(HALF_US);
        return true;
    }
    bool bitOut(bool b) {
        p_.sda(b);
        wait(HALF_US);
        if (!clockUp()) return false;
        p_.scl(false);
        return true;
    }
    bool bitIn(bool& b) {
        p_.sda(true);
        wait(HALF_US);
        if (!clockUp()) return false;
        b = p_.readSda();
        p_.scl(false);
        return true;
    }
    bool start() {
        p_.sda(true);
        if (!clockUp() || !p_.readSda()) return false;
        p_.sda(false);
        wait(HALF_US);
        p_.scl(false);
        return true;
    }
    void stop() {
        p_.sda(false);
        wait(HALF_US);
        clockUp();
        p_.sda(true);
        wait(HALF_US);
    }
    /** False if the clock never came up. [taken]: the receiver acknowledged. */
    bool byteOut(uint8_t v, bool& taken) {
        for (int i = 7; i >= 0; i--) if (!bitOut(v >> i & 1)) return false;
        bool nack = true;
        if (!bitIn(nack)) return false;
        taken = !nack;
        return true;
    }
    bool byteIn(uint8_t& v, bool more) {
        v = 0;
        for (int i = 0; i < 8; i++) { bool b; if (!bitIn(b)) return false; v = uint8_t(v << 1 | (b ? 1 : 0)); }
        return bitOut(!more);
    }
    /** A chip left halfway through a byte holds the data line down. Nine clocks let it finish. */
    bool freeBus() {
        p_.sda(true);
        if (!clockUp()) return false;
        for (int i = 0; i < 9 && !p_.readSda(); i++) { p_.scl(false); wait(HALF_US); if (!clockUp()) return false; }
        if (!p_.readSda()) return false;
        p_.scl(false);
        stop();
        return p_.readSda() && p_.readScl();
    }
    /** Start and address, again and again until it is answered. */
    Sent open(uint8_t address, bool reading) {
        for (int i = 0; i < TRIES && spent_ < LIMIT_US; i++) {
            wait(GAP_US);
            bool taken = false;
            if (!start() || !byteOut(uint8_t(address << 1 | (reading ? 1 : 0)), taken)) { stop(); return Sent::BusStuck; }
            if (taken) return Sent::Yes;
            stop();
        }
        return Sent::NoAnswer;
    }
    Sent write(uint8_t address, const uint8_t* data, uint32_t n) {
        Sent s = open(address, false);
        if (s != Sent::Yes) return s;
        bool taken = true;
        for (uint32_t i = 0; i < n && taken; i++) if (!byteOut(data[i], taken)) taken = false;
        stop();
        return taken ? Sent::Yes : Sent::CutShort;
    }
    Sent read(uint8_t address, uint8_t* out, uint32_t n) {
        Sent s = open(address, true);
        if (s != Sent::Yes) return s;
        bool ok = true;
        for (uint32_t i = 0; i < n && ok; i++) ok = byteIn(out[i], i + 1 < n);
        stop();
        return ok ? Sent::Yes : Sent::CutShort;
    }
};

/**
 * Whether the receiver needs telling. It goes by what the receiver does and not by what it says:
 * the positions that arrive are counted, and only a receiver heard to be slow is told. So a box
 * that restarts beside a receiver already at ten leaves it alone, and one whose receiver restarts
 * tells it again. Five commands at most from one start-up to the next, further apart each time.
 */
class Rate {
public:
    static constexpr uint32_t WINDOW_MS = 3000, FIRST_GAP_MS = 10000;
    static constexpr uint8_t MOST = 5;
    static constexpr uint16_t FAST = 70;       // seven a second or better counts as done

    /** Fixes a second in the last whole window, in tenths. */
    uint16_t hz10() const { return hz10_; }
    uint8_t asked() const { return asked_; }

    /** Call often, with how many positions have arrived since start-up. True when the command should be sent now. */
    bool due(uint32_t nowMs, uint32_t positions) {
        if (!begun_) {
            if (positions == 0) return false;  // not heard yet: it is still starting, or not there
            begun_ = true;
            from_ = nowMs; seen_ = positions;
            return false;
        }
        uint32_t span = nowMs - from_;
        if (span < WINDOW_MS) return false;
        uint32_t n = positions - seen_;
        hz10_ = uint16_t((n * 10000 + span / 2) / span);
        from_ = nowMs; seen_ = positions;
        // two windows in a row: one alone may only be the one it stopped, started or changed in
        slow_ = n > 0 && hz10_ < FAST ? uint8_t(slow_ < 2 ? slow_ + 1 : 2) : 0;
        if (slow_ < 2 || asked_ >= MOST) return false;
        if (asked_ > 0 && nowMs - askedAt_ < FIRST_GAP_MS << (asked_ - 1)) return false;
        asked_++;
        askedAt_ = nowMs;
        return true;
    }

private:
    bool begun_ = false;
    uint32_t from_ = 0, seen_ = 0, askedAt_ = 0;
    uint16_t hz10_ = 0;
    uint8_t asked_ = 0, slow_ = 0;
};

}  // namespace lc76g
}  // namespace m16
