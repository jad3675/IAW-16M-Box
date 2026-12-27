// The whole bench on a desk, with no hardware: the rig's own code (lib/rig) and the box's own
// protocol engine (firmware/lib/m16box), joined by a pretend wire and run in real time. The rig's
// command line is served on a TCP port, so the control program can be pointed at it:
//
//   rig-desk 5701 5702 &
//   python -m rigtool test --auto --rig socket://127.0.0.1:5701 --box socket://127.0.0.1:5702
//
// The second port stands in for the box's own serial port, with the few bench commands the
// control program uses. That part is a copy of what firmware/src/main.cpp says, not that code.
//
//   --no-l      the L wire is not connected
//   --no-aim    the AiM wire is not connected
//   --deaf      the K wire is not connected
//   --old-box   the box's firmware is from before 0.10, with no AiM test pattern
//
// Build: c++ -std=c++17 -O2 -pthread -I lib/rig -I ../../firmware/lib/m16box host/rig_desk.cpp ../../firmware/lib/m16box/m16_box.cpp -o rig-desk
#include <arpa/inet.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <sys/socket.h>
#include <unistd.h>

#include <atomic>
#include <chrono>
#include <csignal>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <mutex>
#include <string>
#include <thread>

#include "m16_aim.h"
#include "m16_bench.h"
#include "m16_box.h"
#include "rig_core.h"

namespace {

uint64_t nowUs() {
    static const auto t0 = std::chrono::steady_clock::now();
    return 1000 + uint64_t(std::chrono::duration_cast<std::chrono::microseconds>(std::chrono::steady_clock::now() - t0).count());
}

bool noL = false, noAim = false, deaf = false, oldBox = false;

// ---------------------------------------------------------------- the wire

struct Byte { uint64_t at; uint8_t byte; };
std::mutex wire;
std::deque<Byte> toBox, toRig;               // guarded by wire
std::atomic<bool> boxSlow{true}, rigSlow{true};
std::atomic<uint32_t> lEdges{0};
std::atomic<uint8_t> dacCode[2];

uint32_t byteUs(bool slow) { return slow ? 8333 : 1280; }

/** Falling edges a byte makes on a line that rests high: the start bit, and every 1 followed by a 0. */
uint32_t fallingEdges(uint8_t b) {
    uint32_t n = 1;
    for (int i = 1; i < 8; i++) if (((b >> (i - 1)) & 1) && !((b >> i) & 1)) n++;
    return n;
}

struct WirePort : m16::Port {
    void setBaud(m16::Baud b) override { boxSlow = b == m16::Baud::Init1200; }
    void write(uint8_t b) override {
        uint64_t at = nowUs() + byteUs(boxSlow);
        std::lock_guard<std::mutex> hold(wire);
        toBox.push_back({at, b});                               // its own echo
        if (!deaf && boxSlow == rigSlow) toRig.push_back({at, b});
        if (!noL) lEdges += fallingEdges(b);                    // the box drives L with the same bytes
    }
    int read(uint32_t timeoutUs) override {
        uint64_t until = nowUs() + timeoutUs;
        for (;;) {
            {
                std::lock_guard<std::mutex> hold(wire);
                if (!toBox.empty() && toBox.front().at <= nowUs()) {
                    uint8_t b = toBox.front().byte;
                    toBox.pop_front();
                    return b;
                }
            }
            if (nowUs() >= until) return -1;
            std::this_thread::sleep_for(std::chrono::microseconds(100));
        }
    }
    void purge() override {
        std::lock_guard<std::mutex> hold(wire);
        while (!toBox.empty() && toBox.front().at <= nowUs()) toBox.pop_front();
    }
    uint64_t micros() override { return nowUs(); }
    void sleepMs(uint32_t ms) override { std::this_thread::sleep_for(std::chrono::milliseconds(ms)); }
};

// ---------------------------------------------------------------- the box

std::mutex latestLock;
m16::Snapshot latestSnapshot;

struct DeskLink : m16::Link {
    void send(const uint8_t*, uint8_t) override {}
    uint8_t poll(uint8_t*, uint8_t) override { return 0; }
    void latest(const m16::Snapshot& s) override { std::lock_guard<std::mutex> hold(latestLock); latestSnapshot = s; }
};

/** The box's wideband inputs, wired to the rig's two outputs. */
struct DeskAnalog : m16::Analog {
    uint8_t read(int16_t mv[2]) override {
        for (int ch = 0; ch < 2; ch++) mv[ch] = int16_t(dacCode[ch] * 3300 / 255);
        return 3;
    }
};

/** A box whose owner has calibrated wideband 1: 0.5 V is lambda 0.70, 4.5 V is lambda 1.30. */
struct DeskStore : m16::Store {
    bool load(m16::Cal cal[2]) override { cal[0].mv1 = 500; cal[0].lambda1 = 700; cal[0].mv2 = 4500; cal[0].lambda2 = 1300; return true; }
    void save(const m16::Cal*) override {}
};

std::atomic<bool> benching{false}, aimPattern{false}, boxConnected{false}, quit{false};

void boxThread() {
    WirePort port;
    DeskLink link;
    DeskAnalog analog;
    DeskStore store;
    m16::Box box(port, link, m16::Box::BootKind::PowerOn, 0, 9, &analog, &store);
    while (!quit) {
        if (benching) { boxConnected = false; std::this_thread::sleep_for(std::chrono::milliseconds(5)); continue; }
        box.step();
        boxConnected = box.connected();
    }
}

// ---------------------------------------------------------------- sockets

int listenOn(int portNumber) {
    int fd = socket(AF_INET, SOCK_STREAM, 0);
    int yes = 1;
    setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &yes, sizeof yes);
    sockaddr_in a{};
    a.sin_family = AF_INET;
    a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    a.sin_port = htons(uint16_t(portNumber));
    if (bind(fd, reinterpret_cast<sockaddr*>(&a), sizeof a) != 0 || listen(fd, 1) != 0) { perror("listen"); std::exit(2); }
    fcntl(fd, F_SETFL, O_NONBLOCK);
    return fd;
}

/** One client at a time on a listening socket, read a character at a time. */
struct Serial {
    int listener, client = -1;
    explicit Serial(int portNumber) : listener(listenOn(portNumber)) {}
    int read() {
        if (client < 0) {
            client = accept(listener, nullptr, nullptr);
            if (client < 0) return -1;
            int yes = 1;
            setsockopt(client, IPPROTO_TCP, TCP_NODELAY, &yes, sizeof yes);
            fcntl(client, F_SETFL, O_NONBLOCK);
        }
        char c;
        ssize_t n = recv(client, &c, 1, 0);
        if (n == 1) return uint8_t(c);
        if (n == 0) { close(client); client = -1; }
        return -1;
    }
    void line(const char* text) {
        if (client < 0) return;
        std::string s = std::string(text) + "\r\n";
        if (send(client, s.data(), s.size(), MSG_NOSIGNAL) < 0) { close(client); client = -1; }
    }
};

Serial* rigSerial = nullptr;

struct DeskBoard : rig::Board {
    void print(const char* line) override { rigSerial->line(line); }
    void dac(uint8_t channel, uint8_t code) override { dacCode[channel] = code; }
    void mac(uint8_t out[6]) override { static const uint8_t m[6] = {0xDE, 0x5C, 0x00, 0x00, 0x00, 0x01}; memcpy(out, m, 6); }
    void pins(int& k, int& l, int& aim) override { k = 1; l = noL ? 0 : 1; aim = 0; }
    uint32_t lEdges() override { return ::lEdges; }
    uint32_t millis() override { return uint32_t(nowUs() / 1000); }
    void rewire(bool, bool) override {}
};

/** The few commands of the box's own serial port that the control program uses. */
void boxCommand(Serial& s, const char* line) {
    char out[200];
    if (!strcmp(line, "@info")) {
        s.line(oldBox ? "@info version=0.9 slot=app0 trial=0 setup=1 mac=DE5C00000002 flash=4194304 rev=301 reset=1 heap=180000 state=3 name=16M Box DESK" : "@info version=0.10 slot=app0 trial=0 setup=1 mac=DE5C00000002 flash=4194304 rev=301 reset=1 heap=180000 state=3 name=16M Box DESK");
    } else if (!strcmp(line, "@bench on")) {
        if (boxConnected) { s.line("@bench refused an ECU is answering"); return; }
        benching = true;
        s.line("@bench on");
    } else if (!strcmp(line, "@bench off")) {
        aimPattern = false;
        benching = false;
        s.line("@bench off");
    } else if (!benching) {
        s.line("@error bench is off");
    } else if (!oldBox && (!strcmp(line, "@aim on") || !strcmp(line, "@aim off"))) {
        aimPattern = line[6] == 'n';
        s.line(aimPattern ? "@aim on" : "@aim off");
    } else if (!strcmp(line, "@adc")) {
        // a real input, a little off: 1% high and 8 mV up on the first, dead on for the second
        int mv1 = dacCode[0] * 3300 / 255 * 101 / 100 + 8, mv2 = dacCode[1] * 3300 / 255;
        snprintf(out, sizeof out, "@adc found=1 mv1=%d mv2=%d good=100 retried=0 lost=0", mv1, mv2);
        s.line(out);
    } else {
        s.line("@error unknown");
    }
}

}  // namespace

int main(int argc, char** argv) {
    int ports[2] = {5701, 5702}, n = 0;
    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "--no-l")) noL = true;
        else if (!strcmp(argv[i], "--no-aim")) noAim = true;
        else if (!strcmp(argv[i], "--deaf")) deaf = true;
        else if (!strcmp(argv[i], "--old-box")) oldBox = true;
        else if (n < 2) ports[n++] = atoi(argv[i]);
    }
    signal(SIGPIPE, SIG_IGN);
    Serial rigPort(ports[0]), boxPort(ports[1]);
    rigSerial = &rigPort;
    DeskBoard board;
    rig::Core core(board);
    std::thread box(boxThread);
    std::printf("rig-desk: the rig on port %d, the box's own port on %d\n", ports[0], ports[1]);
    std::fflush(stdout);

    char boxLine[80];
    size_t boxN = 0;
    uint64_t nextAimUs = nowUs();
    uint8_t aimTick = 0;
    for (;;) {
        uint64_t now = nowUs();
        for (int c; (c = rigPort.read()) >= 0;) core.typed(char(c), now);
        for (int c; (c = boxPort.read()) >= 0;) {
            if (c == '\r') continue;
            if (c == '\n') { boxLine[boxN] = 0; if (boxLine[0] == '@') boxCommand(boxPort, boxLine); boxN = 0; }
            else if (boxN + 1 < sizeof boxLine) boxLine[boxN++] = char(c);
        }

        core.watchLine(true, now);
        rigSlow = core.ecu.speed() == rig::Speed::Init1200;
        for (;;) {
            Byte b;
            {
                std::lock_guard<std::mutex> hold(wire);
                if (toRig.empty() || toRig.front().at > now) break;
                b = toRig.front();
                toRig.pop_front();
            }
            core.heard(b.byte, b.at);
        }
        core.tick(now);
        uint8_t b;
        bool wake;
        while (core.ecu.due(now, b, &wake)) {
            bool slow = wake || core.ecu.speed() == rig::Speed::Init1200;
            core.sending(b, now, byteUs(slow));
            std::lock_guard<std::mutex> hold(wire);
            toRig.push_back({now + byteUs(slow), b});                           // the rig hears itself
            if (slow == boxSlow) toBox.push_back({now + byteUs(slow), b});
        }

        // the box's AiM task: one slot every 10 ms
        while (now >= nextAimUs) {
            nextAimUs += 10000;
            uint8_t packet[5];
            m16::Snapshot s;
            { std::lock_guard<std::mutex> hold(latestLock); s = latestSnapshot; }
            if (aimPattern) s = m16::bench::aimPattern();
            else if (benching) s.polling = false;
            if (!noAim && m16::aim::tick(aimTick, s, packet)) for (uint8_t x : packet) core.aimByte(x);
            aimTick = uint8_t((aimTick + 1) % 100);
        }
        std::this_thread::sleep_for(std::chrono::microseconds(100));
    }
}
