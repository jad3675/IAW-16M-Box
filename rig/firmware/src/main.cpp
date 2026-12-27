// Test rig for the 16M daughter box. An ESP32 dev board on a breadboard that is, to the box:
//
//   the ECU      on the box's K terminal: a 1.6M that announces itself, takes the handshake and
//                answers requests on its 4.096 ms tick (lib/rig/rig_ecu.h)
//   two wideband controllers
//                on the box's wideband inputs: the ESP32's two DAC pins, 0 to about 3.2 V
//   an AiM logger
//                on the box's AiM terminal: reads the RS-232 stream and decodes it (rig_aim.h)
//
// and it watches the L terminal, which must carry the same bytes the box puts on K.
//
// It is driven over USB at 115200 baud by the commands listed in lib/rig/rig_core.h; rig/rigtool
// is the program that does the driving. The wiring is in rig/README.md. This file is the pins.
#include <Arduino.h>
#include <Preferences.h>
#include <esp_mac.h>
#include <driver/gpio.h>
#include <driver/uart.h>

#include "rig_core.h"

#define RIG_STR2_(x) #x
#define RIG_STR_(x) RIG_STR2_(x)
#define RIG_MAJOR_ 1
#define RIG_MINOR_ 0
static_assert(RIG_MAJOR_ == rig::VERSION_MAJOR && RIG_MINOR_ == rig::VERSION_MINOR, "two places hold the version");
// The control program finds this in the file to say which version it carries. The start-up line
// is printed from it, so it is always linked in.
const char RIG_MARKER[] = "16M-RIG-FIRMWARE:" RIG_STR_(RIG_MAJOR_) "." RIG_STR_(RIG_MINOR_) ";";

namespace {

constexpr int PIN_K_TX = 17;      // to the transistor that pulls K low (or an L9637D's TX)
constexpr int PIN_K_RX = 16;      // from K through a divider (or an L9637D's RX)
constexpr int PIN_L = 4;          // from L through a divider
constexpr int PIN_AIM_RX = 27;    // from the box's AiM terminal through a divider and clamp (or a MAX3232)
constexpr int PIN_WB1 = 25;       // DAC 1
constexpr int PIN_WB2 = 26;       // DAC 2
constexpr int PIN_LED = 2;        // the dev board's own LED

constexpr uart_port_t K_UART = UART_NUM_1;
constexpr uart_port_t AIM_UART = UART_NUM_2;

Preferences prefs;
volatile uint32_t lEdgeCount = 0;
void IRAM_ATTR onLEdge() { lEdgeCount = lEdgeCount + 1; }

struct Esp32 : rig::Board {
    void print(const char* line) override { Serial.println(line); }
    void dac(uint8_t channel, uint8_t code) override { dacWrite(channel ? PIN_WB2 : PIN_WB1, code); }
    void mac(uint8_t out[6]) override { esp_read_mac(out, ESP_MAC_WIFI_STA); }
    void pins(int& k, int& l, int& aim) override {
        k = gpio_get_level(gpio_num_t(PIN_K_RX));
        l = gpio_get_level(gpio_num_t(PIN_L));
        aim = gpio_get_level(gpio_num_t(PIN_AIM_RX));
    }
    uint32_t lEdges() override { return lEdgeCount; }
    uint32_t millis() override { return ::millis(); }
    void rewire(bool kThroughChip, bool aimThroughChip) override {
        prefs.putBool("kchip", kThroughChip);
        prefs.putBool("aimchip", aimThroughChip);
        Serial.flush();
        delay(100);
        ESP.restart();
    }
} board;

rig::Core core(board);
rig::Speed lineSpeed = rig::Speed::Init1200;

uint64_t nowUs() { return uint64_t(esp_timer_get_time()); }

void setLineSpeed(rig::Speed s) {
    uart_wait_tx_done(K_UART, pdMS_TO_TICKS(50));
    uart_set_baudrate(K_UART, s == rig::Speed::Init1200 ? 1200 : 7812);
    lineSpeed = s;
}

void beginLines() {
    uart_config_t cfg = {};
    cfg.baud_rate = 1200;
    cfg.data_bits = UART_DATA_8_BITS;
    cfg.parity = UART_PARITY_DISABLE;
    cfg.stop_bits = UART_STOP_BITS_1;
    cfg.flow_ctrl = UART_HW_FLOWCTRL_DISABLE;
    cfg.source_clk = UART_SCLK_DEFAULT;
    uart_driver_install(K_UART, 256, 0, 0, nullptr, 0);
    uart_param_config(K_UART, &cfg);
    // Before the pin is handed over: with a transistor the pin must rest low, or the line is held down.
    uart_set_line_inverse(K_UART, core.kThroughChip ? UART_SIGNAL_INV_DISABLE : UART_SIGNAL_TXD_INV);
    uart_set_pin(K_UART, PIN_K_TX, PIN_K_RX, UART_PIN_NO_CHANGE, UART_PIN_NO_CHANGE);
    uart_set_rx_full_threshold(K_UART, 1);       // every byte as it arrives
    uart_set_rx_timeout(K_UART, 1);

    cfg.baud_rate = 19200;
    uart_driver_install(AIM_UART, 512, 0, 0, nullptr, 0);
    uart_param_config(AIM_UART, &cfg);
    // RS-232 rests negative, which a divider and a clamp turn into a pin resting low.
    uart_set_line_inverse(AIM_UART, core.aimThroughChip ? UART_SIGNAL_INV_DISABLE : UART_SIGNAL_RXD_INV);
    uart_set_pin(AIM_UART, UART_PIN_NO_CHANGE, PIN_AIM_RX, UART_PIN_NO_CHANGE, UART_PIN_NO_CHANGE);
}

}  // namespace

void setup() {
    Serial.setTxBufferSize(2048);
    Serial.begin(115200);
    Serial.setRxFIFOFull(1);        // each character as it arrives: a short command must not wait in the chip for more to follow
    prefs.begin("rig", false);
    core.kThroughChip = prefs.getBool("kchip", false);
    core.aimThroughChip = prefs.getBool("aimchip", false);
    pinMode(PIN_LED, OUTPUT);
    pinMode(PIN_L, INPUT);
    dacWrite(PIN_WB1, 0);
    dacWrite(PIN_WB2, 0);
    beginLines();
    attachInterrupt(PIN_L, onLEdge, FALLING);
    const char* version = strchr(RIG_MARKER, ':') + 1;
    Serial.printf("\n16M test rig, firmware %.*s\n", int(strlen(version)) - 1, version);
}

void loop() {
    uint64_t now = nowUs();
    while (Serial.available() > 0) core.typed(char(Serial.read()), now);

    uint8_t buf[64];
    int n = uart_read_bytes(AIM_UART, buf, sizeof buf, 0);
    for (int i = 0; i < n; i++) core.aimByte(buf[i]);

    bool was = core.lineUp;
    core.watchLine(gpio_get_level(gpio_num_t(PIN_K_RX)) != 0, now);
    if (core.lineUp && !was) uart_flush_input(K_UART);        // whatever a dead line left behind

    if (core.ecu.speed() != lineSpeed) setLineSpeed(core.ecu.speed());

    // Wait for a byte from the box, but never past the moment one of ours is due.
    uint64_t next = core.ecu.nextAt();
    TickType_t wait = (next == 0 || next > now + 2000) ? 1 : 0;       // nothing due soon: sleep up to a millisecond
    uint8_t b;
    if (!core.lineUp) {
        if (wait) vTaskDelay(1);
    } else if (uart_read_bytes(K_UART, &b, 1, wait) == 1) {
        core.heard(b, nowUs());
    }
    core.tick(nowUs());

    bool wake;
    while (core.ecu.due(nowUs(), b, &wake)) {
        // The announcement goes at 1200 baud, which is what the line is at whenever one is waiting.
        core.sending(b, nowUs(), lineSpeed == rig::Speed::Init1200 ? 8333 : 1280);
        uart_write_bytes(K_UART, &b, 1);
    }

    digitalWrite(PIN_LED, core.ecu.inDiag() ? HIGH : core.ecu.powered() ? millis() % 400 < 200 : LOW);
}
