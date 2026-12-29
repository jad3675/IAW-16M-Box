// Rev D's parts. See rev_d.h. The sums and formats are in lib/m16box and tested on a desk
// (host/extra_test.cpp); this file is the wiring between them and the chips.
//
//   UART1 RX  <-  LC76G GPS receiver, its NMEA sentences at 115200 (pin 39)
//   RMT       ->  the AiM output (pin 25), since the GPS has taken the UART it used on rev B
//   I2C 2     <-> LSM6DS3 motion chip (pins 32, 33); and, by hand, the one command the GPS receiver gets
//   SPI       <-> microSD card (5, 18, 19, 23), card switch on pin 4
//   TWAI      <-  CAN transceiver (13, 14), listening only; pin 15 is left alone, which keeps the transceiver silent
//   pin 36    <-  the 12 V rail through 100 k over 10 k
//   pin 2     <-  the accessory plug's button
#include "rev_d.h"

#include <Preferences.h>
#include <SD.h>
#include <SPI.h>
#include <Wire.h>

#include "driver/gpio.h"
#include "driver/rmt_tx.h"
#include "driver/uart.h"
#include "esp_twai.h"
#include "esp_twai_onchip.h"

#include "log_flash.h"
#include "m16_bits.h"
#include "m16_gear.h"
#include "m16_lc76g.h"
#include "m16_proto.h"
#include "m16_nmea.h"
#include "m16_ride.h"

namespace revd {
namespace {

using namespace m16;

constexpr int PIN_SUPPLY = 36, PIN_GPS_RX = 39, PIN_SDA2 = 32, PIN_SCL2 = 33, PIN_GPS_RESET = 26;
constexpr int PIN_CARD_SWITCH = 4, PIN_CARD_CS = 5, PIN_CARD_SCK = 18, PIN_CARD_MISO = 19, PIN_CARD_MOSI = 23;
constexpr int PIN_CAN_TX = 13, PIN_CAN_RX = 14, PIN_BUTTON = 2, PIN_AIM_TX = 25;
constexpr uart_port_t GPS_UART = UART_NUM_1;
constexpr uint32_t AIM_TICK_HZ = 8000000, AIM_BAUD = 19200;

void (*sendFrame)(const uint8_t*, uint8_t) = nullptr;
bool isD = false;

// ---- what the tasks share. Small things, copied whole under the lock.
portMUX_TYPE lock = portMUX_INITIALIZER_UNLOCKED;
Board brd;
Fix fixNow;
Motion motionNow;
Spare spareNow;
volatile uint8_t gearNow = 0;
volatile uint32_t gpsGood = 0, gpsBad = 0, buttonPresses = 0;
volatile uint16_t gpsHz10 = 0;                 // fixes a second, in tenths, as counted
volatile uint8_t gpsAsked = 0, gpsAnswer = 0;  // times told to go to ten, and how the last one went (lc76g::Sent)

template <class T>
T held(const T& v) {
    portENTER_CRITICAL(&lock);
    T copy = v;
    portEXIT_CRITICAL(&lock);
    return copy;
}
void found(uint16_t p, bool yes = true) {
    portENTER_CRITICAL(&lock);
    brd.parts = yes ? brd.parts | p : brd.parts & uint16_t(~p);
    portEXIT_CRITICAL(&lock);
}

// ---- settings, kept with the box's others
struct Settings {
    uint8_t gearbox = 1;        // 0: learn from the ride alone. 1 and up: gear::GEARBOXES, starting with the 916
    uint8_t front = 15, rear = 36;
    uint16_t canKbps = 500;
} settings;
volatile bool gearChanged = true;     // the log task sets its gear model up from the settings

void loadSettings() {
    Preferences p;
    p.begin("m16box", true);
    settings.gearbox = p.getUChar("gbox", 1);
    settings.front = p.getUChar("gfront", 0);
    settings.rear = p.getUChar("grear", 0);
    settings.canKbps = p.getUShort("cankbps", 500);
    p.end();
    if (settings.gearbox > gear::GEARBOX_COUNT) settings.gearbox = 1;
    const gear::Gearbox& g = gear::GEARBOXES[settings.gearbox ? settings.gearbox - 1 : 0];
    if (settings.front < 10 || settings.front > 20) settings.front = g.front;
    if (settings.rear < 30 || settings.rear > 50) settings.rear = g.rear;
}
void saveGear(uint8_t box, uint8_t front, uint8_t rear) {
    Preferences p;
    p.begin("m16box", false);
    p.putUChar("gbox", box); p.putUChar("gfront", front); p.putUChar("grear", rear);
    p.end();
    settings.gearbox = box; settings.front = front; settings.rear = rear;
    gearChanged = true;
}

// ------------------------------------------------------------------ GPS

void gpsTask(void*) {
    // The reset line goes through a transistor: this pin high holds the receiver in reset.
    pinMode(PIN_GPS_RESET, OUTPUT);
    digitalWrite(PIN_GPS_RESET, LOW);
    uart_config_t cfg = {};
    cfg.baud_rate = 115200;                    // as the receiver leaves the factory
    cfg.data_bits = UART_DATA_8_BITS;
    cfg.parity = UART_PARITY_DISABLE;
    cfg.stop_bits = UART_STOP_BITS_1;
    cfg.flow_ctrl = UART_HW_FLOWCTRL_DISABLE;
    cfg.source_clk = UART_SCLK_DEFAULT;
    uart_driver_install(GPS_UART, 2048, 0, 0, nullptr, 0);
    uart_param_config(GPS_UART, &cfg);
    uart_set_pin(GPS_UART, UART_PIN_NO_CHANGE, PIN_GPS_RX, UART_PIN_NO_CHANGE, UART_PIN_NO_CHANGE);
    static Nmea nmea;
    uint8_t buf[128];
    for (;;) {
        int n = uart_read_bytes(GPS_UART, buf, sizeof buf, pdMS_TO_TICKS(50));
        for (int i = 0; i < n; i++) {
            Nmea::Got got = nmea.feed(char(buf[i]), millis());
            if (got == Nmea::Got::Nothing) continue;
            if (!held(brd).has(part::GPS)) { found(part::GPS); Serial.println("GPS receiver found"); }
            if (got == Nmea::Got::Other) continue;
            portENTER_CRITICAL(&lock);
            fixNow = nmea.fix;
            portEXIT_CRITICAL(&lock);
            if (got == Nmea::Got::Position && sendFrame) {
                uint8_t f[20];
                sendFrame(f, extra::frame::gps(nmea.fix, gearNow, f));
            }
        }
        gpsGood = nmea.good;
        gpsBad = nmea.bad;
    }
}

// ------------------------------------------------------------------ CAN, listening only

twai_node_handle_t canNode = nullptr;
volatile uint32_t canFrames = 0, canLastId = 0;

bool IRAM_ATTR canHeard(twai_node_handle_t node, const twai_rx_done_event_data_t*, void*) {
    uint8_t data[8];
    twai_frame_t f = {};
    f.buffer = data;
    f.buffer_len = sizeof data;
    if (twai_node_receive_from_isr(node, &f) == ESP_OK) {
        canFrames = canFrames + 1;
        canLastId = f.header.id;
    }
    return false;
}

void canBegin() {
    // Pin 15 is the transceiver's "silent" input and has a pull-up on the board. It is not
    // touched here, so the transceiver cannot drive the bus whatever the controller does; the
    // controller is told to listen only as well.
    twai_onchip_node_config_t cfg = {};
    cfg.io_cfg.tx = gpio_num_t(PIN_CAN_TX);
    cfg.io_cfg.rx = gpio_num_t(PIN_CAN_RX);
    cfg.io_cfg.quanta_clk_out = gpio_num_t(-1);
    cfg.io_cfg.bus_off_indicator = gpio_num_t(-1);
    cfg.bit_timing.bitrate = uint32_t(settings.canKbps) * 1000;
    cfg.tx_queue_depth = 1;
    cfg.flags.enable_listen_only = 1;
    twai_event_callbacks_t cbs = {};
    cbs.on_rx_done = canHeard;
    bool ok = twai_new_node_onchip(&cfg, &canNode) == ESP_OK && twai_node_register_event_callbacks(canNode, &cbs, nullptr) == ESP_OK &&
              twai_node_enable(canNode) == ESP_OK;
    found(part::CAN, ok);
    Serial.printf(ok ? "CAN listening at %u kbit/s. The box does not transmit.\n" : "CAN did not start (%u kbit/s)\n", unsigned(settings.canKbps));
}

// ------------------------------------------------------------------ AiM through the pulse generator

rmt_channel_handle_t aimChannel = nullptr;
rmt_encoder_handle_t aimEncoder = nullptr;

void aimBegin() {
    rmt_tx_channel_config_t cfg = {};
    cfg.gpio_num = gpio_num_t(PIN_AIM_TX);
    cfg.clk_src = RMT_CLK_SRC_DEFAULT;
    cfg.resolution_hz = AIM_TICK_HZ;
    cfg.mem_block_symbols = 64;
    cfg.trans_queue_depth = 2;
    cfg.flags.init_level = 1;                  // a serial line rests high
    rmt_copy_encoder_config_t enc = {};
    if (rmt_new_tx_channel(&cfg, &aimChannel) != ESP_OK || rmt_new_copy_encoder(&enc, &aimEncoder) != ESP_OK || rmt_enable(aimChannel) != ESP_OK) {
        aimChannel = nullptr;
        Serial.println("AiM output did not start");
    }
}

// ------------------------------------------------------------------ motion chip, supply, button, frames

bool imuWrite(uint8_t reg, uint8_t v) {
    Wire1.beginTransmission(extra::IMU_ADDRESS);
    Wire1.write(reg);
    Wire1.write(v);
    return Wire1.endTransmission() == 0;
}
bool imuRead(uint8_t reg, uint8_t* out, uint8_t n) {
    Wire1.beginTransmission(extra::IMU_ADDRESS);
    Wire1.write(reg);
    if (Wire1.endTransmission(false) != 0) return false;
    if (Wire1.requestFrom(extra::IMU_ADDRESS, n) != n) return false;
    for (uint8_t i = 0; i < n; i++) out[i] = uint8_t(Wire1.read());
    return true;
}
bool imuStart() {
    uint8_t who = 0;
    return imuRead(extra::IMU_WHO_AM_I, &who, 1) && who == extra::IMU_NAME && imuWrite(extra::IMU_CTRL3_C, extra::IMU_BDU_AUTOINC) &&
           imuWrite(extra::IMU_CTRL1_XL, extra::IMU_XL_104HZ_8G) && imuWrite(extra::IMU_CTRL2_G, extra::IMU_G_104HZ_1000DPS);
}

/** The second I2C bus as two plain pins, for the GPS receiver's command. The board has the pull-ups. */
struct BusPins : lc76g::Pins {
    BusPins() {
        for (int pin : {PIN_SDA2, PIN_SCL2}) {
            gpio_set_level(gpio_num_t(pin), 1);                // let go before it becomes an output
            gpio_config_t c = {};
            c.pin_bit_mask = 1ULL << pin;
            c.mode = GPIO_MODE_INPUT_OUTPUT_OD;
            gpio_config(&c);
        }
    }
    void sda(bool release) override { gpio_set_level(gpio_num_t(PIN_SDA2), release); }
    void scl(bool release) override { gpio_set_level(gpio_num_t(PIN_SCL2), release); }
    bool readSda() override { return gpio_get_level(gpio_num_t(PIN_SDA2)); }
    bool readScl() override { return gpio_get_level(gpio_num_t(PIN_SCL2)); }
    void waitUs(uint32_t us) override {
        if (us >= 1000) vTaskDelay(pdMS_TO_TICKS((us + 999) / 1000) + 1);      // one more: the first tick may be nearly over
        else delayMicroseconds(us);
    }
};

/** Tells the receiver to go to ten fixes a second. The motion chip's bus is borrowed for it, for about 60 ms. */
void gpsFaster() {
    Wire1.end();
    lc76g::Sent s;
    {
        BusPins pins;
        s = lc76g::Mailbox(pins).send(lc76g::TEN_A_SECOND);
    }
    Wire1.begin(PIN_SDA2, PIN_SCL2, 400000);
    gpsAnswer = uint8_t(s);
    static const char* const SAID[] = {"sent", "the bus is held down", "no answer", "no room", "cut short"};
    Serial.printf("GPS receiver told to report ten times a second: %s\n", SAID[uint8_t(s)]);
}

volatile uint32_t rideNow = 0, rowsDropped = 0;
volatile uint8_t logWhere = 0;                 // extra::frame::Log

void sensorTask(void*) {
    Wire1.begin(PIN_SDA2, PIN_SCL2, 400000);
    pinMode(PIN_BUTTON, INPUT_PULLUP);         // no pull-up on the board: this pin has to be free at start-up
    pinMode(PIN_CARD_SWITCH, INPUT_PULLUP);
    bool imu = false, wasDown = false;
    int misses = 0;
    uint32_t tick = 0, nextTry = 0;
    lc76g::Rate rate;
    TickType_t wake = xTaskGetTickCount();
    for (;;) {
        vTaskDelayUntil(&wake, pdMS_TO_TICKS(20));
        tick++;
        uint32_t now = millis();
        if (rate.due(now, held(fixNow).count)) {
            gpsFaster();
            gpsAsked = rate.asked();
            wake = xTaskGetTickCount();        // no hurrying to make up for the time it took
            now = millis();
        }
        gpsHz10 = rate.hz10();
        if (!imu && int32_t(now - nextTry) >= 0) {
            imu = imuStart();
            nextTry = now + 2000;
            misses = 0;
            if (imu) { found(part::MOTION); Serial.println("Motion chip found"); }
        }
        if (imu) {
            uint8_t raw[12];
            if (imuRead(extra::IMU_OUTX_L_G, raw, sizeof raw)) {
                Motion m = extra::motion(raw);
                portENTER_CRITICAL(&lock);
                motionNow = m;
                portEXIT_CRITICAL(&lock);
                misses = 0;
            } else if (++misses >= 10) {       // a fifth of a second of silence: it has gone
                imu = false;
                found(part::MOTION, false);
                portENTER_CRITICAL(&lock);
                motionNow = Motion();
                portEXIT_CRITICAL(&lock);
                Serial.println("Motion chip stopped answering");
            }
        }
        if (tick % 5 == 0) {                   // ten times a second
            bool down = digitalRead(PIN_BUTTON) == LOW;
            if (down && !wasDown) buttonPresses = buttonPresses + 1;
            wasDown = down;
            uint16_t supply = extra::supplyMv(analogReadMilliVolts(PIN_SUPPLY));
            portENTER_CRITICAL(&lock);
            spareNow.button = down;
            spareNow.supplyMv = supply;
            portEXIT_CRITICAL(&lock);
        }
        if (!sendFrame) continue;
        uint8_t f[20];
        if (tick % 10 == 0 && imu) sendFrame(f, extra::frame::motion(held(motionNow), f));
        if (tick % 50 == 0) sendFrame(f, extra::frame::spare(held(spareNow), f));
        if (tick % 50 == 25) {
            uint32_t dropped = rowsDropped;
            sendFrame(f, extra::frame::board(held(brd), settings.gearbox, settings.front, settings.rear, extra::frame::Log(uint8_t(logWhere)), uint16_t(rideNow),
                                             settings.canKbps, uint16_t(canFrames), uint8_t(dropped > 255 ? 255 : dropped), f));
            if (canFrames > 0 && !held(brd).has(part::CAN_HEARD)) found(part::CAN_HEARD);
        }
    }
}

// ------------------------------------------------------------------ the ride log

QueueHandle_t toLog = nullptr;
LogFlash logFlash;
ride::Ring ring(logFlash);
gear::Model gearModel;
gear::Tracker tracker(gearModel);

bool cardIn = false;
uint32_t rideCounter = 0, copiedThrough = 0;
volatile uint32_t rowsWritten = 0, cardFailures = 0, ridesCopied = 0;
volatile uint8_t testAsked = 0;                // bench: write a made-up ride and read it back. 1 wherever a ride would go, 2 the card, 3 flash
volatile int32_t testBack = -1;
volatile uint8_t testWhere = 0;

void ridePath(uint32_t id, char* out, size_t cap) { snprintf(out, cap, "/16M-%05u.csv", unsigned(id)); }

void keep(const char* key, uint32_t v) {
    Preferences p;
    p.begin("m16box", false);
    p.putUInt(key, v);
    p.end();
}

bool cardMount() {
    SPI.begin(PIN_CARD_SCK, PIN_CARD_MISO, PIN_CARD_MOSI, PIN_CARD_CS);
    if (!SD.begin(PIN_CARD_CS, SPI, 20000000)) { SD.end(); return false; }
    if (SD.cardType() == CARD_NONE) { SD.end(); return false; }
    return true;
}
/** Whether the card that was there still is: the folder has to be read from it. */
bool cardStillThere() {
    File root = SD.open("/");
    bool ok = root && root.isDirectory();
    if (root) root.close();
    return ok;
}
void cardGone() {
    SD.end();
    cardIn = false;
    found(part::CARD, false);
    cardFailures = cardFailures + 1;
    Serial.println("Card gone");
}

/** A ride on its way to a card: lines gathered, written a block at a time, made safe every second. */
struct CardFile {
    File file;
    char buf[2048];
    size_t n = 0;
    uint32_t syncedAt = 0;

    bool open(uint32_t id) {
        char path[24];
        ridePath(id, path, sizeof path);
        file = SD.open(path, FILE_WRITE);
        n = 0;
        syncedAt = millis();
        return file && text(ride::COLUMNS);
    }
    bool write() {
        bool ok = n == 0 || file.write(reinterpret_cast<const uint8_t*>(buf), n) == n;
        n = 0;
        return ok;
    }
    bool text(const char* line) {
        size_t len = strlen(line);
        if (n + len + 1 > sizeof buf && !write()) return false;
        memcpy(buf + n, line, len);
        n += len;
        buf[n++] = '\n';
        return true;
    }
    bool row(const ride::Row& r) {
        char line[ride::LINE_CAP];
        return ride::line(r, line, sizeof line) == 0 || text(line);
    }
    /** What has been gathered goes to the card and the card's own tables are brought up to date. */
    bool sync() {
        syncedAt = millis();
        if (!write()) return false;
        file.flush();
        return !file.getWriteError();
    }
    void close() { if (file) { write(); file.close(); } }
};
CardFile rideFile, copyFile;

struct Riding {
    extra::frame::Log where = extra::frame::Log::Off;
    uint32_t id = 0;
    uint32_t startStampMs = 0;                 // the first sample's own time: a row's time is counted from it
    uint32_t lastRowMs = 0, lastTurningMs = 0;
} riding;
bool copyWanted = false;                       // look for rides in flash to take to the card: after a card turns up, after a ride

void rideToFlash() {
    if (ring.ready()) { ring.start(riding.id); riding.where = extra::frame::Log::Flash; }
    else riding.where = extra::frame::Log::Off;
    logWhere = uint8_t(riding.where);
}

void rideStart(uint32_t nowMs, uint32_t stampMs) {
    if (rideCounter < ring.maxRide()) rideCounter = ring.maxRide();
    riding.id = ++rideCounter;
    keep("ride", rideCounter);
    riding.startStampMs = stampMs;
    riding.lastRowMs = riding.lastTurningMs = nowMs;
    if (cardIn && rideFile.open(riding.id)) riding.where = extra::frame::Log::Card;
    else {
        if (cardIn) cardGone();
        rideToFlash();
    }
    logWhere = uint8_t(riding.where);
    rideNow = riding.id;
    if (riding.where != extra::frame::Log::Off) Serial.printf("Ride %u: logging to %s\n", unsigned(riding.id), riding.where == extra::frame::Log::Card ? "the card" : "the box's own flash");
}

void rideStop() {
    if (riding.where == extra::frame::Log::Card) rideFile.close();
    if (riding.where == extra::frame::Log::Flash) ring.stop();
    if (riding.where != extra::frame::Log::Off) Serial.printf("Ride %u ended\n", unsigned(riding.id));
    riding.where = extra::frame::Log::Off;
    logWhere = 0;
    copyWanted = true;
}

void rideRow(const ride::Row& row) {
    if (riding.where == extra::frame::Log::Card) {
        bool ok = rideFile.row(row);
        if (ok && millis() - rideFile.syncedAt >= 1000) ok = rideFile.sync();
        if (!ok) {                             // the card has gone or will not take it: carry on in flash
            rideFile.file.close();
            cardGone();
            rideToFlash();
        }
    }
    if (riding.where == extra::frame::Log::Flash) {
        uint8_t rec[ride::RECORD];
        ride::pack(row, rec);
        ring.append(rec);
    }
    if (riding.where != extra::frame::Log::Off) rowsWritten = rowsWritten + 1;
}

/** Rides in the box's flash go to a card when there is one, oldest first, a sector's worth at a time. */
struct Copy {
    bool active = false;
    ride::Ride ride;
    ride::Ring::Reader* reader = nullptr;
    uint8_t* sector = nullptr;

    void end(bool whole) {
        copyFile.close();
        delete reader;
        reader = nullptr;
        free(sector);
        sector = nullptr;
        active = false;
        if (!whole) return;
        copiedThrough = ride.lastSeq;
        keep("copied", copiedThrough);
        ridesCopied = ridesCopied + 1;
        Serial.printf("Ride %u copied to the card\n", unsigned(ride.id));
    }
    /** One step. False when there is nothing (more) to copy. */
    bool step() {
        if (!active) {
            if (!copyWanted) return false;
            // the oldest ride not yet copied. This reads every sector's header: not something to do ten times a second.
            if (ring.rides(&ride, 1, copiedThrough, true) == 0) { copyWanted = false; return false; }
            sector = static_cast<uint8_t*>(malloc(ride::Flash::SECTOR));
            if (!sector) return false;
            reader = new ride::Ring::Reader(ring, ride, sector);
            if (!copyFile.open(ride.id)) { end(false); cardGone(); return false; }
            active = true;
        }
        ride::Row row;
        for (uint32_t i = 0; i < ride::Ring::PER_SECTOR; i++) {
            if (!reader->next(row)) {
                bool ok = copyFile.sync();
                end(ok);
                if (!ok) cardGone();
                return ok;
            }
            if (!copyFile.row(row)) { end(false); cardGone(); return false; }
        }
        return true;
    }
} copying;

/** For the bench, with no ECU: a made-up ride of 120 rows written wherever a ride would go, and read back. */
void logTest() {
    testBack = -1;
    uint32_t id = (rideCounter < ring.maxRide() ? ring.maxRide() : rideCounter) + 1;
    rideCounter = id;
    keep("ride", id);
    ride::Row row;
    row.ecu.polling = true;
    row.ecu.revWord = 5000; row.ecu.tps = 100; row.ecu.water = 135; row.ecu.air = 78; row.ecu.battery = 222;
    row.fix = held(fixNow); row.motion = held(motionNow); row.spare = held(spareNow);
    int back = 0;
    uint8_t asked = testAsked;
    if (asked == 2 && !cardIn) { testWhere = 0; testBack = -1; return; }
    if (cardIn && asked != 3) {
        testWhere = 1;
        static CardFile f;
        char path[24];
        ridePath(id, path, sizeof path);
        bool ok = f.open(id);
        for (uint32_t i = 0; ok && i < 120; i++) { row.timeMs = i * 33; ok = f.row(row); }
        ok = ok && f.sync();
        f.close();
        File in = ok ? SD.open(path, FILE_READ) : File();
        while (in && in.available()) if (in.read() == '\n') back++;
        if (in) in.close();
        back -= 1;                             // the header
    } else if (ring.ready()) {
        testWhere = 2;
        uint8_t rec[ride::RECORD];
        ring.start(id);
        for (uint32_t i = 0; i < 120; i++) { row.timeMs = i * 33; ride::pack(row, rec); ring.append(rec); }
        ring.stop();
        static ride::Ride list[24];
        int n = ring.rides(list, 24, 0);
        uint8_t* sector = static_cast<uint8_t*>(malloc(ride::Flash::SECTOR));
        if (n > 0 && list[n - 1].id == id && sector) {
            ride::Ring::Reader reader(ring, list[n - 1], sector);
            while (reader.next(row)) back++;
        }
        free(sector);
    } else testWhere = 0;
    testBack = back;
}

void logTask(void*) {
    if (logFlash.begin() && ring.begin()) found(part::FLASH_LOG);
    {
        Preferences p;
        p.begin("m16box", true);
        rideCounter = p.getUInt("ride", 0);
        copiedThrough = p.getUInt("copied", 0);
        p.end();
    }
    if (ring.ready()) Serial.printf("Ride log: %u MB of the box's own flash, about %u minutes\n", unsigned(logFlash.length >> 20),
                                    unsigned(uint64_t(ring.sectors()) * ride::Ring::PER_SECTOR / 30 / 60));

    uint32_t lastFixCount = 0, nextCardLook = 0;
    bool fixNew = false;
    for (;;) {
        Snapshot s;
        bool got = xQueueReceive(toLog, &s, pdMS_TO_TICKS(copying.active ? 2 : 100)) == pdTRUE;
        uint32_t now = millis();

        if (gearChanged) {
            gearChanged = false;
            if (settings.gearbox == 0) gearModel.seed(nullptr, 0);
            else {
                double seeds[gear::MAX_GEARS];
                gear::GEARBOXES[settings.gearbox - 1].ratios(settings.front, settings.rear, seeds);
                gearModel.seed(seeds, gear::MAX_GEARS);
            }
            tracker.reset();
        }

        Fix fx = held(fixNow);
        if (got) tracker.sample(double(s.stampUs) / 1e6, scale::rpm(s.revWord));
        if (fx.count != lastFixCount) {
            lastFixCount = fx.count;
            fixNew = true;
            // a receiver with no position counts as no speed, which lets go of any gear on show
            tracker.fix(double(fx.atMs) / 1e3, fx.valid ? fx.kmh100 / 100.0 : 0.0);
        }
        if (!extra::fixFresh(fx, now)) fx.valid = false;
        gearNow = uint8_t(tracker.gear());

        if (got && s.polling) {
            bool turning = (s.fgstat & FGSTAT_ENGINE_TURNING) || scale::rpm(s.revWord) > 0;
            // only where there is somewhere to put it: a ride that could not be kept is not started, numbered or announced
            if (riding.where == extra::frame::Log::Off && turning && !testAsked && (cardIn || ring.ready())) {
                if (copying.active) copying.end(false);            // the ride comes first; the copy starts again later
                rideStart(now, uint32_t(s.stampUs / 1000));
            }
            if (riding.where != extra::frame::Log::Off) {
                if (turning) riding.lastTurningMs = now;
                riding.lastRowMs = now;
                ride::Row row;
                row.timeMs = uint32_t(s.stampUs / 1000) - riding.startStampMs;
                row.ecu = s;
                row.gear = gearNow;
                row.fix = fx;
                row.fixNew = fixNew && fx.valid;
                row.motion = held(motionNow);
                row.spare = held(spareNow);
                rideRow(row);
                fixNew = false;
            }
        }
        // a ride ends when the ECU has said nothing for three seconds, or the engine has stood for ten
        if (riding.where != extra::frame::Log::Off && (now - riding.lastRowMs > 3000 || now - riding.lastTurningMs > 10000)) rideStop();

        if (riding.where != extra::frame::Log::Off) continue;
        // ---- between rides: the bench test, the card, and copying
        if (testAsked) { logTest(); testAsked = 0; }
        if (int32_t(now - nextCardLook) >= 0 && !copying.active) {
            nextCardLook = now + 5000;
            if (!cardIn) {
                cardIn = cardMount();
                if (cardIn) { found(part::CARD); copyWanted = true; Serial.printf("Card found, %u MB\n", unsigned(SD.cardSize() >> 20)); }
            } else if (!cardStillThere()) cardGone();
        }
        if (cardIn && ring.ready()) copying.step();
    }
}

// ------------------------------------------------------------------ the rides page

int queryInt(const String& request, const char* key, int otherwise) {
    int q = request.indexOf('?');
    if (q < 0) return otherwise;
    String find = String(key) + "=";
    for (int at = q + 1; at > 0;) {
        if (request.startsWith(find, at)) {
            int v = 0, digits = 0;
            for (int i = at + int(find.length()); i < int(request.length()) && isDigit(request[i]) && digits < 7; i++, digits++) v = v * 10 + (request[i] - '0');
            return digits ? v : otherwise;
        }
        at = request.indexOf('&', at) + 1;
    }
    return otherwise;
}

void sendHtml(WiFiClient& c, const String& body) {
    c.printf("HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\nContent-Length: %u\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n", unsigned(body.length()));
    c.print(body);
}

String fixedText(int32_t v, int places) {
    char t[20];
    ride::detail::Out o{t, sizeof t};
    o.fixed(v, places);
    return String(t);
}

void ridesPage(WiFiClient& c) {
    Board b = held(brd);
    Fix fx = held(fixNow);
    Motion m = held(motionNow);
    Spare sp = held(spareNow);
    String h;
    h.reserve(6000);
    h += "<!doctype html><meta name=viewport content='width=device-width, initial-scale=1'><title>16M Box: rides and board</title>"
         "<body style='font:16px sans-serif;background:#14161a;color:#e8e6e1;padding:16px;line-height:1.5;max-width:44em'>"
         "<style>a{color:#8ab4f8}td,th{padding:2px 14px 2px 0;text-align:left}input,select{font:inherit;width:5em}</style>"
         "<p><a href='/'>Back to the live page</a></p><h2>Rides</h2>";
    if (!isD) h += "<p>This board has no card slot and no room in its flash for rides. Record with the 16M Diag app, or with the live page's own Record button.</p>";
    else {
        extra::frame::Log where = extra::frame::Log(uint8_t(logWhere));
        if (where != extra::frame::Log::Off) h += String("<p><b>Recording ride ") + unsigned(rideNow) + (where == extra::frame::Log::Card ? " to the card.</b></p>" : " to the box's own flash.</b></p>");
        else h += "<p>A ride is recorded by itself whenever the engine runs: to the card if there is one, otherwise to the box's own flash, where the oldest ride makes way for the newest.</p>";
        h += "<table><tr><th>Ride</th><th>Where</th><th>Size</th></tr>";
        int listed = 0;
        if (cardIn) {
            File root = SD.open("/");
            for (File f = root ? root.openNextFile() : File(); f && listed < 60; f = root.openNextFile()) {
                String name = f.name();
                if (!f.isDirectory() && name.startsWith("16M-") && name.endsWith(".csv") && name.length() == 13) {
                    h += "<tr><td><a href='/ride?card=" + name.substring(4, 9) + "'>" + name + "</a></td><td>card</td><td>" + String(unsigned(f.size() / 1024)) + " kB</td></tr>";
                    listed++;
                }
                f.close();
            }
            if (root) root.close();
        }
        if (ring.ready()) {
            static ride::Ride list[24];
            int n = ring.rides(list, 24, copiedThrough);
            for (int i = n - 1; i >= 0; i--, listed++) {
                char name[24];
                ridePath(list[i].id, name, sizeof name);
                h += String("<tr><td><a href='/ride?flash=") + unsigned(list[i].id) + "'>" + (name + 1) + "</a></td><td>box</td><td>about " +
                     unsigned(uint64_t(list[i].sectors) * ride::Ring::PER_SECTOR / 30 / 60 + 1) + " min</td></tr>";
            }
        }
        h += "</table>";
        if (!listed) h += "<p>None yet.</p>";
        h += "<p>A ride opens in the <a href='/viewer'>log viewer</a>. It holds where the bike went: think before passing one on.</p>";

        h += "<h2>Gear</h2><form action='/gear'><p>Gearbox <select name=box style='width:8em'>";
        h += String("<option value=0") + (settings.gearbox == 0 ? " selected" : "") + ">learn from riding</option>";
        for (int i = 0; i < gear::GEARBOX_COUNT; i++)
            h += String("<option value=") + (i + 1) + (settings.gearbox == i + 1 ? " selected>" : ">") + gear::GEARBOXES[i].name + "</option>";
        h += String("</select> front <input name=front type=number min=10 max=20 value=") + settings.front + "> rear <input name=rear type=number min=30 max=50 value=" + settings.rear +
             "> <input type=submit value=Save style='width:auto'></p></form><p>Gear now: " + (gearNow ? String(gearNow) : String("not known")) +
             ". It comes from engine speed and GPS speed, so it needs a fix, the clutch out and more than 15 km/h.</p>";
    }

    h += "<h2>Board</h2><table>";
    auto line = [&](const char* what, const String& says) { h += String("<tr><th>") + what + "</th><td>" + says + "</td></tr>"; };
    line("Board", isD ? String("rev D, ") + b.flashMb + " MB flash" : String("rev B"));
    if (isD) {
        line("GPS", !b.has(part::GPS) ? String("no receiver heard") : !extra::fixFresh(fx, millis()) ? String("receiver heard, no fix yet. ") + fx.sats + " satellites" :
                    fixedText(fx.lat1e7 / 10, 6) + ", " + fixedText(fx.lon1e7 / 10, 6) + ", " + fixedText((fx.kmh100 + 5) / 10, 1) + " km/h, " + fx.sats + " satellites, " + fixedText(gpsHz10, 1) + " fixes a second");
        line("Motion", m.valid ? fixedText(m.accelMg[0], 3) + ", " + fixedText(m.accelMg[1], 3) + ", " + fixedText(m.accelMg[2], 3) + " g" : String("no chip answering"));
        line("Card", cardIn ? String(unsigned(SD.cardSize() >> 20)) + " MB" : String("none"));
        line("Ride log in flash", ring.ready() ? String("about ") + unsigned(uint64_t(ring.sectors()) * ride::Ring::PER_SECTOR / 30 / 60) + " minutes" : String("none"));
        line("Spare inputs", sp.valid ? fixedText(sp.ainMv[0], 3) + " V, " + fixedText(sp.ainMv[1], 3) + " V, thermistor " +
                                            (extra::thermOhm(sp.thermMv) ? String(unsigned(extra::thermOhm(sp.thermMv))) + " ohm" : String("open")) + ", sensor supply " + fixedText(sp.rail5Mv, 3) + " V"
                                      : String("not answering"));
        line("Supply", fixedText(sp.supplyMv / 10, 2) + " V");
        line("CAN", b.has(part::CAN) ? String("listening at ") + settings.canKbps + " kbit/s, " + unsigned(canFrames) + " frames heard. The box does not transmit." : String("not started"));
    }
    h += "</table>";
    sendHtml(c, h);
}

void sendRideHead(WiFiClient& c, uint32_t id) {
    char name[24];
    ridePath(id, name, sizeof name);
    c.printf("HTTP/1.1 200 OK\r\nContent-Type: text/csv; charset=utf-8\r\nContent-Disposition: attachment; filename=\"%s\"\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n", name + 1);
}

/** Writes all of it or gives up: a phone that has walked off must not hold the page up for ever. */
bool sendAll(WiFiClient& c, const uint8_t* p, size_t n) {
    for (uint32_t since = millis(); n > 0;) {
        if (!c.connected() || millis() - since > 8000) return false;
        size_t w = c.write(p, n);
        if (w == 0) { vTaskDelay(2); continue; }
        p += w;
        n -= w;
        since = millis();
    }
    return true;
}

void sendCardRide(WiFiClient& c, uint32_t id) {
    char path[24];
    ridePath(id, path, sizeof path);
    File f = cardIn ? SD.open(path, FILE_READ) : File();
    if (!f) { c.print("HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"); return; }
    sendRideHead(c, id);
    uint8_t* buf = static_cast<uint8_t*>(malloc(1024));
    for (int n; buf && (n = f.read(buf, 1024)) > 0;) if (!sendAll(c, buf, size_t(n))) break;
    free(buf);
    f.close();
}

void sendFlashRide(WiFiClient& c, uint32_t id) {
    static ride::Ride list[24];
    int n = ring.ready() ? ring.rides(list, 24, 0) : 0, at = -1;
    for (int i = 0; i < n; i++) if (list[i].id == id) at = i;
    uint8_t* sector = at < 0 ? nullptr : static_cast<uint8_t*>(malloc(ride::Flash::SECTOR));
    char* out = sector ? static_cast<char*>(malloc(1400)) : nullptr;
    if (!out) { free(sector); c.print("HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"); return; }
    sendRideHead(c, id);
    size_t len = size_t(snprintf(out, 1400, "%s\n", ride::COLUMNS));
    ride::Ring::Reader reader(ring, list[at], sector);
    ride::Row row;
    bool ok = true;
    while (ok && reader.next(row)) {
        if (len + ride::LINE_CAP + 1 > 1400) { ok = sendAll(c, reinterpret_cast<const uint8_t*>(out), len); len = 0; }
        size_t m = ride::line(row, out + len, 1400 - len - 1);
        if (m) { len += m; out[len++] = '\n'; }
    }
    if (ok && len) sendAll(c, reinterpret_cast<const uint8_t*>(out), len);
    free(out);
    free(sector);
}

}  // namespace

// ------------------------------------------------------------------ what main.cpp sees

void begin(bool revD, void (*send)(const uint8_t*, uint8_t)) {
    isD = revD;
    sendFrame = send;
    loadSettings();
    uint32_t physical = 0;
    if (esp_flash_get_physical_size(nullptr, &physical) == ESP_OK) brd.flashMb = uint8_t(physical >> 20);
    if (!isD) return;
    found(part::ADC2);
    toLog = xQueueCreate(64, sizeof(Snapshot));
    aimBegin();
    canBegin();
    xTaskCreatePinnedToCore(gpsTask, "gps", 3072, nullptr, 3, nullptr, 0);
    xTaskCreatePinnedToCore(sensorTask, "sensors", 3072, nullptr, 3, nullptr, 0);
    xTaskCreatePinnedToCore(logTask, "ridelog", 8192, nullptr, 2, nullptr, 0);
}

Board board() { return held(brd); }

void sample(const Snapshot& s) {
    if (toLog && xQueueSend(toLog, &s, 0) != pdTRUE && logWhere != 0) rowsDropped = rowsDropped + 1;
}

void spareInputs(const int16_t mv[4], bool ok) {
    portENTER_CRITICAL(&lock);
    spareNow.valid = ok;
    if (ok) {
        spareNow.ainMv[0] = mv[0];
        spareNow.ainMv[1] = mv[1];
        spareNow.thermMv = uint16_t(mv[2] < 0 ? 0 : mv[2]);
        spareNow.rail5Mv = uint16_t(mv[3] < 0 ? 0 : mv[3]);
    }
    portEXIT_CRITICAL(&lock);
}

aim::Road road() {
    aim::Road r;
    if (!isD) return r;
    Fix fx = held(fixNow);
    r.speedValid = extra::fixFresh(fx, millis());
    r.kmh10 = uint16_t((fx.kmh100 + 5) / 10);
    r.gear = gearNow;
    return r;
}

bool ownsAim() { return isD; }

void aimWrite(const uint8_t packet[5]) {
    if (!aimChannel) return;
    static rmt_symbol_word_t symbols[26];
    bits::Run runs[50];
    size_t n = bits::runs(packet, 5, runs, 50);
    if (n == 0 || n % 2) return;                       // starts low and ends high, so always a whole number of pairs
    rmt_tx_wait_all_done(aimChannel, 20);              // the last packet used the same memory; it took 2.6 ms and that was 10 ms ago
    uint32_t bit = 0;
    for (size_t i = 0; i < n; i++) {
        // each edge is placed from the start of the packet, so the rounding does not add up along it
        uint32_t from = bits::edge(bit, AIM_TICK_HZ, AIM_BAUD), to = bits::edge(bit + runs[i].bits, AIM_TICK_HZ, AIM_BAUD);
        bit += runs[i].bits;
        rmt_symbol_word_t& s = symbols[i / 2];
        if (i % 2 == 0) { s.level0 = runs[i].high; s.duration0 = to - from; }
        else { s.level1 = runs[i].high; s.duration1 = to - from; }
    }
    rmt_transmit_config_t tx = {};
    tx.flags.eot_level = 1;
    rmt_transmit(aimChannel, aimEncoder, symbols, n / 2 * sizeof(rmt_symbol_word_t), &tx);
}

bool command(const char* s, bool benching) {
    if (!strcmp(s, "@board")) {
        char words[120];
        held(brd).words(words, sizeof words);
        Serial.printf("\n@board %s\n", words);
    } else if (!strcmp(s, "@gps")) {
        Fix f = held(fixNow);
        Serial.printf("\n@gps heard=%d good=%u bad=%u fixes=%u valid=%d age=%d lat=%d lon=%d kmh100=%u sats=%u hdop10=%u alt=%d utc=%u hz10=%u asked=%u answer=%u\n", held(brd).has(part::GPS),
                      unsigned(gpsGood), unsigned(gpsBad), unsigned(f.count), extra::fixFresh(f, millis()), f.count ? int(millis() - f.atMs) : -1, int(f.lat1e7), int(f.lon1e7),
                      f.kmh100, f.sats, f.hdop10, f.altM, unsigned(f.utc), unsigned(gpsHz10), unsigned(gpsAsked), unsigned(gpsAnswer));
    } else if (!strcmp(s, "@imu")) {
        Motion m = held(motionNow);
        Serial.printf("\n@imu found=%d ax=%d ay=%d az=%d gx=%d gy=%d gz=%d\n", m.valid, m.accelMg[0], m.accelMg[1], m.accelMg[2], m.gyroDps10[0], m.gyroDps10[1], m.gyroDps10[2]);
    } else if (!strcmp(s, "@spare")) {
        Spare sp = held(spareNow);
        Serial.printf("\n@spare found=%d ain1=%d ain2=%d therm=%u ohm=%u rail5=%u supply=%u button=%d presses=%u\n", sp.valid, sp.ainMv[0], sp.ainMv[1], sp.thermMv,
                      unsigned(extra::thermOhm(sp.thermMv)), sp.rail5Mv, sp.supplyMv, sp.button, unsigned(buttonPresses));
    } else if (!strcmp(s, "@card")) {
        Serial.printf("\n@card slot=%d switch=%d in=%d mb=%u failures=%u\n", isD, isD ? digitalRead(PIN_CARD_SWITCH) : -1, cardIn, cardIn ? unsigned(SD.cardSize() >> 20) : 0u, unsigned(cardFailures));
    } else if (!strcmp(s, "@can")) {
        Serial.printf("\n@can on=%d kbps=%u frames=%u last=%X\n", held(brd).has(part::CAN), unsigned(settings.canKbps), unsigned(canFrames), unsigned(canLastId));
    } else if (!strcmp(s, "@gear")) {
        Serial.printf("\n@gear box=%s front=%u rear=%u gear=%u counted=%d known=%d", settings.gearbox ? gear::GEARBOXES[settings.gearbox - 1].name : "none", settings.front, settings.rear,
                      gearNow, gearModel.total(), gearModel.count());
        for (int i = 0; i < gearModel.count(); i++) Serial.printf(" r%d=%u", i + 1, unsigned(gearModel.ratio(i) * 10 + 0.5));      // rpm per km/h, in tenths
        Serial.println();
    } else if (!strcmp(s, "@log")) {
        static ride::Ride list[24];
        int n = ring.ready() ? ring.rides(list, 24, copiedThrough) : 0;
        Serial.printf("\n@log where=%u ride=%u rows=%u dropped=%u sectors=%u written=%u failed=%u kept=%d copied=%u counter=%u\n", unsigned(logWhere), unsigned(rideNow),
                      unsigned(rowsWritten), unsigned(rowsDropped), unsigned(ring.ready() ? ring.sectors() : 0), unsigned(ring.written), unsigned(ring.failed), n,
                      unsigned(ridesCopied), unsigned(rideCounter));
    } else if (!strcmp(s, "@log test") || !strcmp(s, "@log test card") || !strcmp(s, "@log test flash")) {
        if (!benching) { Serial.println("\n@error bench is off"); return true; }
        if (!isD) { Serial.println("\n@log test=1 where=0 rows=120 back=-1"); return true; }
        testAsked = s[9] == 0 ? 1 : s[10] == 'c' ? 2 : 3;
        for (uint32_t since = millis(); testAsked && millis() - since < 20000;) delay(10);
        Serial.printf("\n@log test=1 where=%u rows=120 back=%d\n", unsigned(testWhere), testAsked ? -1 : int(testBack));
    } else return false;
    return true;
}

bool http(WiFiClient& c, const String& request) {
    if (request.startsWith("GET /rides")) { ridesPage(c); return true; }
    if (request.startsWith("GET /ride?")) {
        int card = queryInt(request, "card", -1), flash = queryInt(request, "flash", -1);
        if (card >= 0) sendCardRide(c, uint32_t(card));
        else if (flash >= 0) sendFlashRide(c, uint32_t(flash));
        else c.print("HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n");
        return true;
    }
    if (request.startsWith("GET /gear?")) {
        int box = queryInt(request, "box", -1), front = queryInt(request, "front", -1), rear = queryInt(request, "rear", -1);
        if (box >= 0 && box <= gear::GEARBOX_COUNT && front >= 10 && front <= 20 && rear >= 30 && rear <= 50) saveGear(uint8_t(box), uint8_t(front), uint8_t(rear));
        c.print("HTTP/1.1 302 Found\r\nLocation: /rides\r\nContent-Length: 0\r\nConnection: close\r\n\r\n");
        return true;
    }
    return false;
}

}  // namespace revd
