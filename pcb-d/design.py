"""Parts and nets for the daughter box PCB, rev D. One list feeds the schematic, the board,
the parts lists and the JLCPCB order files. Rev B is in ../pcb and is the board that exists.
Rev C is in ../pcb-c: drawn, never built.

Rev D is rev C's circuit on the same processor pins, with the screw terminals replaced by two
sealed headers (an 8-way for the bike, a 14-way for everything else), and with a CAN
transceiver, a 5 V supply for it and for sensors, a second ADC with two 0-5 V inputs and a
temperature input, and an input for a button.

Pin numbers are the footprint's pad numbers.
Carried over from rev B, where they were checked against the data sheets and then built:
  L9637D (SOIC-8):   1 RX, 2 LO, 3 VCC, 4 TX, 5 GND, 6 K, 7 VS, 8 LI
  ADS1115 (VSSOP-10): 1 ADDR, 2 ALERT, 3 GND, 4-7 AIN0-3, 8 VDD, 9 SDA, 10 SCL
  MAX3232 (SOIC-16): 1 C1+, 2 V+, 3 C1-, 4 C2+, 5 C2-, 6 V-, 7 T2OUT, 8 R2IN, 9 R2OUT,
                     10 T2IN, 11 T1IN, 12 R1OUT, 13 R1IN, 14 T1OUT, 15 GND, 16 VCC
  K7803-1000R3 (SIP-3): 1 Vin, 2 GND, 3 Vout
  Diodes: pad 1 is the cathode. Electrolytic: pad 1 is +. LED: pad 1 is the cathode.
New in rev C, from the makers' documents, not yet built:
  ESP32-WROOM-32E: 4 IO36, 5 IO39, 6 IO34, 7 IO35, 8 IO32, 9 IO33, 10 IO25, 11 IO26, 12 IO27,
                   26 IO4, 29 IO5, 30 IO18, 31 IO19, 37 IO23 (the rest as rev B)
  LC76G (Quectel hardware design 1.2): 1 GND, 2 TXD, 3 RXD, 4 1PPS, 6 V_BCKP, 8 VCC,
                   9 RESET_N, 10 GND, 11 RF_IN, 12 GND, 14 VDD_RF, 16 SDA, 17 SCL.
                   5, 7, 13, 15, 18 left open. Pads 19-28 are under the module and are not
                   on the L76 footprint: nothing on this board needs them.
  LSM6DS3TR-C (LGA-14): 1 SA0, 2 SDx, 3 SCx, 4 INT1, 5 VDDIO, 6 GND, 7 GND, 8 VDD, 9 INT2,
                   10 NC, 11 NC, 12 CS, 13 SCL, 14 SDA
  CH340C (SOP-16): 1 GND, 2 TXD, 3 RXD, 4 V3, 5 UD+, 6 UD-, 13 DTR, 14 RTS, 16 VCC
  AMS1117-3.3 (SOT-223): 1 GND, 2 and tab OUT, 3 IN
  SS8050 (SOT-23): 1 base, 2 emitter, 3 collector
  USB-C 16-pin: A1/A12/B1/B12 GND, A4/A9/B4/B9 VBUS, A5 CC1, B5 CC2, A6/B6 D+, A7/B7 D-
New in rev D, from the makers' documents, not yet built:
  ESP32-WROOM-32E: 13 IO14, 16 IO13, 23 IO15, 24 IO2
  TJA1051T/3 (SO-8, NXP data sheet): 1 TXD, 2 GND, 3 VCC (5 V), 4 RXD, 5 VIO, 6 CANL, 7 CANH,
                   8 S (high = listen only)
  K7805-1000R3 (SIP-3): 1 Vin, 2 GND, 3 Vout, as the K7803
  XKB K776280WR-08 / -14: see footprints.py
"""

FP = "/usr/share/kicad/footprints"

R0805 = "Resistor_SMD:R_0805_2012Metric"
C0805 = "Capacitor_SMD:C_0805_2012Metric"
C0603 = "Capacitor_SMD:C_0603_1608Metric"
C1206 = "Capacitor_SMD:C_1206_3216Metric"
HDR8 = "box:XKB_K776280WR-08"
HDR14 = "box:XKB_K776280WR-14"
SOIC8 = "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm"
SIP3 = "Converter_DCDC:Converter_DCDC_TRACO_TSR-1_THT"
SJ_CLOSED = "Jumper:SolderJumper-2_P1.3mm_Bridged_RoundedPad1.0x1.5mm"
SJ_OPEN = "Jumper:SolderJumper-2_P1.3mm_Open_RoundedPad1.0x1.5mm"
TP = "TestPoint:TestPoint_Pad_D1.5mm"
SOT23 = "Package_TO_SOT_SMD:SOT-23"
F1812 = "Fuse:Fuse_1812_4532Metric"
SW = "Button_Switch_SMD:SW_Push_1P1T_XKB_TS-1187A"
HOLE = "MountingHole:MountingHole_3.2mm_M3"
SDSLOT = "Connector_Card:microSD_HC_Molex_104031-0811"

# LCSC (JLCPCB) part for each value + footprint.
# "rev B" = ordered and assembled on rev B. "2026-12-24" = part page found on that day; stock
# at JLC's assembly line was not checked and has to be when the order is placed.
LCSC = {
    ("ESP32-WROOM-32E-N16", "RF_Module:ESP32-WROOM-32E"): ("C701343", "Espressif ESP32-WROOM-32E-N16, 16 MB"),
    ("L9637D", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm"): ("C153038", "ST E-L9637D013TR"),
    ("ADS1115", "Package_SO:VSSOP-10_3x3mm_P0.5mm"): ("C37593", "TI ADS1115IDGSR"),
    ("MAX3232", "Package_SO:SOIC-16_3.9x9.9mm_P1.27mm"): ("C15846", "Maxim MAX3232ESE+T"),
    ("K7803-1000R3", "Converter_DCDC:Converter_DCDC_TRACO_TSR-1_THT"): ("C5369647", "YLPTEC K7803-1000R3, 6-36 V in"),
    ("SMCJ24A", "Diode_SMD:D_SMC"): ("C10771", "SMCJ24A, 1.5 kW unidirectional TVS"),
    ("SS34", "Diode_SMD:D_SMA"): ("C8678", "SS34, 3 A 40 V Schottky"),
    ("220uF 35V", "Capacitor_SMD:CP_Elec_8x10.5"): ("C2983323", "GVT1V227M0810CNVC"),
    ("100nF", C0805): ("C28233", "Samsung CL21B104KCFNNNE, 100 V"),
    ("1uF", C0805): ("C28323", "Samsung CL21B105KBFNNNE"),
    ("10uF", C1206): ("C13585", "Samsung CL31A106KBHNNNE"),
    ("10k", R0805): ("C17414", "UniOhm 0805W8F1002T5E"),
    ("1k", R0805): ("C17513", "UniOhm 0805W8F1001T5E"),
    ("10k 0.1%", R0805): ("C110775", "Yageo RT0805BRD0710KL, 0.1% thin film"),
    ("510 1W", "Resistor_SMD:R_2512_6332Metric"): ("C36171", "UniOhm 25121WJ0511T4E"),
    ("LED", "LED_SMD:LED_0805_2012Metric"): ("C2295", "KT-0805R red"),
    ("RESET", SW): ("C318884", "XKB TS-1187A-B-A-B"),
    ("BOOT", SW): ("C318884", "XKB TS-1187A-B-A-B"),
    # ---- new in rev C
    ("4.7k", R0805): ("C17673", "UniOhm 0805W8F4701T5E"),
    ("5.1k", R0805): ("C27834", "UniOhm 0805W8F5101T5E"),
    ("100k", R0805): ("C149504", "UniOhm 0805W8F1003T5E"),
    ("10R", R0805): ("C17415", "UniOhm 0805W8F100JT5E"),
    ("100pF", C0603): ("C14858", "Samsung CL10C101JB8NNNC, C0G"),
    ("68nH", "Inductor_SMD:L_0603_1608Metric"): ("C98082", "Murata LQW18AN68NJ00D"),
    ("0.5A 30V", F1812): ("C12559", "RUILON SMD1812P050TF/30, resettable"),
    ("LC76G", "RF_GPS:Quectel_L76"): ("C7437114", "Quectel LC76GABMD"),
    ("LSM6DS3TR-C", "Package_LGA:LGA-14_3x2.5mm_P0.5mm_LayoutBorder3x4y"): ("C967633", "ST LSM6DS3TR-C"),
    ("CH340C", "Package_SO:SOIC-16_3.9x9.9mm_P1.27mm"): ("C84681", "WCH CH340C"),
    ("AMS1117-3.3", "Package_TO_SOT_SMD:SOT-223-3_TabPin2"): ("C6186", "AMS1117-3.3"),
    ("SS8050", SOT23): ("C2150", "JSCJ SS8050"),
    ("USB-C", "Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12"): ("C165948", "HRO TYPE-C-31-M-12"),
    ("U.FL", "Connector_Coaxial:U.FL_Hirose_U.FL-R-SMT-1_Vertical"): ("C88374", "Hirose U.FL-R-SMT-1(80)"),
    # ---- new in rev D. Found in JLC's catalogue on 2026-12-26.
    ("BIKE", HDR8): ("C2997453", "XKB K776280WR-08-PTSNB, 8-way sealed header, black (key 1), tin"),
    ("ACC", HDR14): ("C2997458", "XKB K776280WR-14-PTSNB, 14-way sealed header, black (key 1), tin"),
    ("TJA1051T/3", SOIC8): ("C38695", "NXP TJA1051T/3/1J"),
    ("K7805-1000R3", SIP3): ("C2992391", "YLPTEC K7805-1000R3, 8-36 V in, 5 V 1 A"),
    ("120R", R0805): ("C17437", "UniOhm 0805W8F1200T5E"),
    ("microSD", SDSLOT): ("C585350", "Molex 104031-0811, push-pull, with card switch"),
}

def r(value, a, b, fp=R0805, note=""):
    return ("Device:R", value, fp, {"1": a, "2": b}, note)


def c(value, a, b, fp=C0805, note=""):
    return ("Device:C", value, fp, {"1": a, "2": b}, note)


def tp(value, net, note=""):
    return ("Connector:TestPoint", value, TP, {"1": net}, note)


def npn(b, e, col, note=""):
    return ("Transistor_BJT:Q_NPN_BEC", "SS8050", SOT23, {"1": b, "2": e, "3": col}, note)


def fuse(a, b, note=""):
    return ("Device:Polyfuse", "0.5A 30V", F1812, {"1": a, "2": b}, note)


# ref: (symbol, value, footprint, {pin: net}, note)
PARTS = {
    # ---- power: switched 12 V in, resettable fuse, surge and reverse protection, 3.3 V
    # ---- the two plugs. Pin 1 is the far row's left pin, looking into the header from outside.
    "J20": ("Connector_Generic:Conn_01x08", "BIKE", HDR8,
            {"1": "VIN_T", "2": "GND", "3": "KLINE", "4": "LLINE", "5": "ECU_GND",
             "6": "CANH", "7": "CANL", "8": "BIKE_SP"},
            "bike: +12 V switched, ground, K, L, ECU ground, CAN, one spare"),
    "J21": ("Connector_Generic:Conn_01x14", "ACC", HDR14,
            {"1": "WB1", "2": "WB1R", "3": "WB2", "4": "WB2R", "5": "GND",
             "6": "V5_OUT", "7": "AIN1", "8": "AIN2", "9": "TEMP",
             "10": "AIM_232", "11": "AIM_GND", "12": "CANH", "13": "CANL", "14": "BTN_IN"},
            "accessories: widebands, sensor ground, 5 V out, two 0-5 V inputs, temperature, AiM, CAN, button"),
    "F1": fuse("VIN_T", "VIN", "protects the board; the fuse at the tap protects the wire"),
    "D2": ("Device:D_TVS", "SMCJ24A", "Diode_SMD:D_SMC", {"1": "VIN", "2": "GND"}, "TVS, unidirectional"),
    "D1": ("Device:D_Schottky", "SS34", "Diode_SMD:D_SMA", {"1": "V12P", "2": "VIN"}, "reverse polarity"),
    "C1": ("Device:C_Polarized", "220uF 35V", "Capacitor_SMD:CP_Elec_8x10.5", {"1": "V12P", "2": "GND"}, ""),
    "C2": c("100nF", "V12P", "GND"),
    "U2": ("Converter_DCDC:TSR_1-2433", "K7803-1000R3", "Converter_DCDC:Converter_DCDC_TRACO_TSR-1_THT",
           {"1": "V12P", "2": "GND", "3": "+3V3"}, "TSR 1 pinout"),
    "C12": c("10uF", "+3V3", "GND", C1206),
    # the box's own reading of its supply: 11:1, so 16 V reads 1.45 V
    "R30": r("100k", "V12P", "VSENSE", note="supply divider"),
    "R31": r("10k", "VSENSE", "GND", note="supply divider"),
    "C30": c("100nF", "VSENSE", "GND"),
    # ---- USB-C: programming and bench power. The bridge runs from the 3.3 V rail, so it is
    # never half-powered. The USB regulator joins the rail through JP5.
    "J7": ("Connector:USB_C_Receptacle_USB2.0_16P", "USB-C", "Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12",
           {"A1": "GND", "A12": "GND", "B1": "GND", "B12": "GND", "S1": "GND",
            "A4": "VBUS", "A9": "VBUS", "B4": "VBUS", "B9": "VBUS", "A5": "CC1", "B5": "CC2",
            "A6": "USB_DP", "B6": "USB_DP", "A7": "USB_DM", "B7": "USB_DM"}, ""),
    "R22": r("5.1k", "CC1", "GND"),
    "R23": r("5.1k", "CC2", "GND"),
    "D4": ("Device:D_Schottky", "SS34", "Diode_SMD:D_SMA", {"1": "V5", "2": "VBUS"}, "keeps 3.3 V out of the cable"),
    "C20": c("10uF", "V5", "GND", C1206),
    "U7": ("Regulator_Linear:AMS1117-3.3", "AMS1117-3.3", "Package_TO_SOT_SMD:SOT-223-3_TabPin2",
           {"1": "GND", "2": "V33U", "3": "V5"}, "bench power from USB"),
    "C21": c("10uF", "V33U", "GND", C1206),
    "JP5": ("Jumper:SolderJumper_2_Bridged", "USB 3V3", SJ_CLOSED, {"1": "V33U", "2": "+3V3"}, "cut to take USB power off the rail"),
    "U8": ("box:CH340C_3V3", "CH340C", "Package_SO:SOIC-16_3.9x9.9mm_P1.27mm",
           {"1": "GND", "2": "CH_TXD", "3": "TXD0", "4": "+3V3", "5": "USB_DP", "6": "USB_DM",
            "13": "DTR", "14": "RTS", "16": "+3V3"}, "USB-serial"),
    "C19": c("100nF", "+3V3", "GND", note="at the bridge"),
    "R24": r("1k", "CH_TXD", "RXD0", note="lets an adapter on the pads override the bridge"),
    "Q1": npn("Q1B", "RTS", "EN", "auto reset"),
    "R20": r("10k", "DTR", "Q1B"),
    "Q2": npn("Q2B", "DTR", "IO0", "auto boot"),
    "R21": r("10k", "RTS", "Q2B"),
    # ---- ESP32, 16 MB
    "U6": ("RF_Module:ESP32-WROOM-32E", "ESP32-WROOM-32E-N16", "RF_Module:ESP32-WROOM-32E",
           {"1": "GND", "15": "GND", "38": "GND", "39": "GND", "2": "+3V3", "3": "EN",
            "25": "IO0", "27": "K_RX", "28": "K_TX", "33": "SDA", "36": "SCL",
            "10": "AIM_TX", "12": "LED", "34": "RXD0", "35": "TXD0",
            "4": "VSENSE", "5": "GPS_TXD", "6": "IMU_INT", "7": "GPS_PPS", "8": "SDA2", "9": "SCL2",
            "11": "GPS_RST", "26": "SD_DET", "29": "SD_CS", "30": "SD_SCK", "31": "SD_MISO", "37": "SD_MOSI",
            "16": "CAN_TX", "13": "CAN_RX", "23": "CAN_S", "24": "BTN"}, ""),
    "C9": c("10uF", "+3V3", "GND", C1206, "at module pin 2"),
    "C10": c("100nF", "+3V3", "GND", note="at module pin 2"),
    "R12": r("10k", "+3V3", "EN"),
    "C11": c("1uF", "EN", "GND"),
    "R13": r("10k", "+3V3", "IO0"),
    "SW1": ("Switch:SW_Push", "RESET", SW, {"1": "EN", "2": "GND"}, ""),
    "SW2": ("Switch:SW_Push", "BOOT", SW, {"1": "IO0", "2": "GND"}, ""),
    "R2": r("1k", "LED", "LED_A"),
    "D3": ("Device:LED", "LED", "LED_SMD:LED_0805_2012Metric", {"1": "GND", "2": "LED_A"}, ""),
    # ---- K and L drivers, as rev B
    "U1": ("box:L9637D", "L9637D", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm",
           {"1": "K_RX", "3": "+3V3", "4": "K_TX", "5": "GND", "6": "K_DRV", "7": "V12P"}, "K driver"),
    "C3": c("100nF", "V12P", "GND"),
    "C4": c("100nF", "+3V3", "GND"),
    "R1": r("510 1W", "V12P", "K_DRV", "Resistor_SMD:R_2512_6332Metric", "K pull-up"),
    "JP3": ("Jumper:SolderJumper_2_Bridged", "K", SJ_CLOSED, {"1": "K_DRV", "2": "KLINE"}, "cut to free K"),
    "U5": ("box:L9637D", "L9637D", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm",
           {"3": "+3V3", "4": "K_TX", "5": "GND", "6": "L_DRV", "7": "V12P"}, "L driver"),
    "C7": c("100nF", "V12P", "GND"),
    "C8": c("100nF", "+3V3", "GND"),
    "R3": r("510 1W", "V12P", "L_DRV", "Resistor_SMD:R_2512_6332Metric", "L pull-up"),
    "JP4": ("Jumper:SolderJumper_2_Bridged", "L", SJ_CLOSED, {"1": "L_DRV", "2": "LLINE"}, "cut to free L"),
    "F2": fuse("ECU_GND", "GND", "ECU plug ground to board ground"),
    # ---- wideband: ADS1115, two differential pairs through matched halving dividers, as rev B
    "U3": ("Analog_ADC:ADS1115IDGS", "ADS1115", "Package_SO:VSSOP-10_3x3mm_P0.5mm",
           {"1": "GND", "3": "GND", "4": "A0", "5": "A1", "6": "A2", "7": "A3", "8": "+3V3",
            "9": "SDA", "10": "SCL"}, "address 48h"),
    "C13": c("100nF", "+3V3", "GND"),
    "R15": r("4.7k", "+3V3", "SDA", note="I2C pull-up"),
    "R16": r("4.7k", "+3V3", "SCL", note="I2C pull-up"),
    "R4": r("10k 0.1%", "WB1", "A0"), "R5": r("10k 0.1%", "A0", "GND"),
    "R6": r("10k 0.1%", "WB1R", "A1"), "R7": r("10k 0.1%", "A1", "GND"),
    "R8": r("10k 0.1%", "WB2", "A2"), "R9": r("10k 0.1%", "A2", "GND"),
    "R10": r("10k 0.1%", "WB2R", "A3"), "R11": r("10k 0.1%", "A3", "GND"),
    "C5": c("100nF", "A0", "A1"),
    "C6": c("100nF", "A2", "A3"),
    "JP1": ("Jumper:SolderJumper_2_Open", "WB1 RET", SJ_OPEN, {"1": "WB1R", "2": "GND"}, "bridge if no separate return"),
    "JP2": ("Jumper:SolderJumper_2_Open", "WB2 RET", SJ_OPEN, {"1": "WB2R", "2": "GND"}, "bridge if no separate return"),
    # ---- AiM: MAX3232, first driver only, as rev B
    "U4": ("Interface_UART:MAX3232", "MAX3232", "Package_SO:SOIC-16_3.9x9.9mm_P1.27mm",
           {"1": "C1P", "2": "VPOS", "3": "C1N", "4": "C2P", "5": "C2N", "6": "VNEG",
            "10": "GND", "11": "AIM_TX", "14": "AIM_232", "15": "GND", "16": "+3V3"}, ""),
    "C14": c("100nF", "C1P", "C1N"),
    "C15": c("100nF", "C2P", "C2N"),
    "C16": c("100nF", "VPOS", "GND"),
    "C17": c("100nF", "GND", "VNEG"),
    "C18": c("100nF", "+3V3", "GND"),
    "F3": fuse("AIM_GND", "GND", "AiM ground to board ground"),
    # ---- GPS: Quectel LC76G on the second I2C bus, active antenna on a u.FL lead.
    # The antenna feed (10 R, 68 nH, 100 pF block) is the one on Waveshare's ESP32-S3 GPS board.
    "U9": ("box:LC76G", "LC76G", "RF_GPS:Quectel_L76",
           {"1": "GND", "10": "GND", "12": "GND", "8": "+3V3", "6": "+3V3", "2": "GPS_TXD", "3": "GPS_RXD",
            "4": "GPS_PPS", "9": "GPS_NRST", "11": "GPS_RF", "14": "GPS_VRF", "16": "SDA2", "17": "SCL2"}, "I2C 50h/54h"),
    "C22": c("10uF", "+3V3", "GND", C1206, "at the receiver"),
    "C23": c("100nF", "+3V3", "GND", note="at the receiver"),
    "R25": r("10R", "GPS_VRF", "GPS_BIAS", note="antenna supply"),
    "C24": c("100nF", "GPS_BIAS", "GND"),
    "C27": c("100pF", "GPS_BIAS", "GND", C0603),
    "L1": ("Device:L", "68nH", "Inductor_SMD:L_0603_1608Metric", {"1": "GPS_BIAS", "2": "GPS_ANT"}, "feeds the antenna, blocks the signal"),
    "C28": c("100pF", "GPS_RF", "GPS_ANT", C0603, "blocks the antenna supply from the input"),
    "J10": ("Connector:Conn_Coaxial", "U.FL", "Connector_Coaxial:U.FL_Hirose_U.FL-R-SMT-1_Vertical",
            {"1": "GPS_ANT", "2": "GND"}, "active GPS antenna, 3.3 V"),
    # RESET_N has its own pull-up to 1.8 V inside the receiver and must not be driven high
    "Q3": npn("Q3B", "GND", "GPS_NRST", "pin 26 high = receiver held in reset"),
    "R26": r("10k", "GPS_RST", "Q3B"),
    "R27": r("10k", "Q3B", "GND"),
    "R28": r("4.7k", "+3V3", "SDA2", note="I2C pull-up"),
    "R29": r("4.7k", "+3V3", "SCL2", note="I2C pull-up"),
    # ---- motion: LSM6DS3TR-C on the second I2C bus, address 6Ah
    "U10": ("Sensor_Motion:LSM6DS3", "LSM6DS3TR-C", "Package_LGA:LGA-14_3x2.5mm_P0.5mm_LayoutBorder3x4y",
            {"1": "GND", "2": "GND", "3": "GND", "4": "IMU_INT", "5": "+3V3", "6": "GND", "7": "GND",
             "8": "+3V3", "12": "+3V3", "13": "SCL2", "14": "SDA2"}, "address 6Ah"),
    "C25": c("100nF", "+3V3", "GND", note="at the motion chip, VDD"),
    "C26": c("100nF", "+3V3", "GND", note="at the motion chip, VDDIO"),
    # ---- microSD slot, SPI. Pins: 1 DAT2, 2 CS, 3 data in, 4 supply, 5 clock, 6 ground,
    # 7 data out, 8 DAT1; 9 and 10 are the card switch, 11 the shell.
    "J11": ("Connector:Micro_SD_Card_Det2", "microSD", SDSLOT,
            {"1": "SD_D2", "2": "SD_CS", "3": "SD_MOSI", "4": "+3V3", "5": "SD_SCK", "6": "GND",
             "7": "SD_MISO", "8": "SD_D1", "9": "GND", "10": "SD_DET", "11": "GND"}, "card in from the board edge"),
    "R32": r("10k", "+3V3", "SD_CS", note="also holds pin 5 high at start-up"),
    "R33": r("10k", "+3V3", "SD_MISO"),
    "R34": r("10k", "+3V3", "SD_D1", note="unused card line"),
    "R35": r("10k", "+3V3", "SD_D2", note="unused card line"),
    "C31": c("100nF", "+3V3", "GND", note="at the card"),
    "C32": c("10uF", "+3V3", "GND", C1206, "at the card"),
    # ---- 5 V for the CAN transceiver and for sensors, from the 12 V rail
    "U12": ("Converter_DCDC:TSR_1-2433", "K7805-1000R3", SIP3, {"1": "V12P", "2": "GND", "3": "V5S"}, "TSR 1 pinout"),
    "C40": c("100nF", "V12P", "GND", note="at the 5 V regulator"),
    "C41": c("10uF", "V5S", "GND", C1206),
    "F4": fuse("V5S", "V5_OUT", "5 V out to sensors"),
    # ---- CAN: TJA1051T/3, 5 V supply, 3.3 V logic. S is pulled high, so the box only listens
    # until the firmware pulls pin 15 low. One bus, brought out on both plugs.
    "U11": ("Interface_CAN_LIN:TJA1051T-3", "TJA1051T/3", SOIC8,
            {"1": "CAN_TX", "2": "GND", "3": "V5S", "4": "CAN_RXD", "5": "+3V3", "6": "CANL", "7": "CANH", "8": "CAN_S"}, ""),
    "C42": c("100nF", "V5S", "GND", note="at the transceiver, VCC"),
    "C43": c("100nF", "+3V3", "GND", note="at the transceiver, VIO"),
    "R40": r("1k", "CAN_RXD", "CAN_RX", note="pin 14 can drive at start-up"),
    "R41": r("10k", "+3V3", "CAN_S", note="listen only until the firmware says otherwise"),
    "R42": r("120R", "CANH", "CAN_T", note="termination"),
    "JP6": ("Jumper:SolderJumper_2_Bridged", "CAN TERM", SJ_CLOSED, {"1": "CAN_T", "2": "CANL"}, "cut if the box is not at an end of the bus"),
    # ---- spare inputs: a second ADS1115 on the first I2C bus, address 49h.
    # AIN1 and AIN2 are 0-5 V through halving dividers, like the widebands but against ground.
    # TEMP is a thermistor to ground with a 4.7 k pull-up to 3.3 V. The fourth channel reads
    # the 5 V output, so a sensor that follows its supply can be corrected.
    "U13": ("Analog_ADC:ADS1115IDGS", "ADS1115", "Package_SO:VSSOP-10_3x3mm_P0.5mm",
            {"1": "+3V3", "3": "GND", "4": "B0", "5": "B1", "6": "B2", "7": "B3", "8": "+3V3",
             "9": "SDA", "10": "SCL"}, "address 49h"),
    "C44": c("100nF", "+3V3", "GND", note="at the second ADC"),
    "R50": r("10k 0.1%", "AIN1", "B0"), "R51": r("10k 0.1%", "B0", "GND"),
    "R52": r("10k 0.1%", "AIN2", "B1"), "R53": r("10k 0.1%", "B1", "GND"),
    "R54": r("4.7k", "+3V3", "TEMP", note="thermistor pull-up"),
    "R55": r("10k", "TEMP", "B2", note="protects the ADC"),
    "R56": r("10k 0.1%", "V5_OUT", "B3"), "R57": r("10k 0.1%", "B3", "GND"),
    "C50": c("100nF", "B0", "GND"), "C51": c("100nF", "B1", "GND"),
    "C52": c("100nF", "B2", "GND"), "C53": c("100nF", "B3", "GND"),
    # ---- button: to ground, through 4.7 k to pin 2. No pull-up on the board: pin 2 has to be
    # low or open for the module to take a download, so the firmware turns its own on.
    "R58": r("4.7k", "BTN_IN", "BTN", note="protects pin 2"),
    "C54": c("100nF", "BTN", "GND"),
    # ---- bare pads on the underside: test points and a way in without USB
    "TP1": tp("K", "KLINE"), "TP2": tp("L", "LLINE"), "TP3": tp("TX", "K_TX"), "TP4": tp("RX", "K_RX"),
    "TP5": tp("3V3", "+3V3"), "TP6": tp("12V", "V12P"), "TP7": tp("GND", "GND"),
    "TP8": tp("TXD0", "TXD0", "serial out"), "TP9": tp("RXD0", "RXD0", "serial in"),
    "TP10": tp("EN", "EN"), "TP11": tp("IO0", "IO0"),
    "TP12": tp("GPS RX", "GPS_RXD", "the receiver's serial input"),
    "TP13": tp("SPARE", "BIKE_SP", "bike plug pin 8"),
    "H1": ("Mechanical:MountingHole", "M3", HOLE, {}, ""),
    "H2": ("Mechanical:MountingHole", "M3", HOLE, {}, ""),
}

BOTTOM = {r_ for r_ in PARTS if r_.startswith("TP")}     # bare pads, on the underside
NO_PART = {r_ for r_ in PARTS if r_[:2] in ("TP", "JP") or r_[0] == "H"}
POWER_NETS = {"VIN_T", "VIN", "V12P", "GND", "+3V3", "VBUS", "V5", "V33U", "V5S", "V5_OUT"}
