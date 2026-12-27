"""What the ECU's bytes mean, both ways. The box's firmware/lib/m16box/m16_scale.h is the authority
for the direction the box works in; test_rigtool.py checks this file against it, value by value."""

TEMP_OFFSET = 55


def rpm(word):
    """Engine speed word: microseconds per quarter revolution."""
    return 0 if word in (0, 0xFFFF) else min(65535, 15000000 // word)


def throttle_words(raw):
    return 0 if raw <= 8 else (((raw - 8) * 7536 + 50) // 100 if raw <= 171 else 12575 + (raw - 172) * 288)


def throttle_tenths(raw):
    return (throttle_words(raw) * 1000 + 20480) // 40960


def battery_mv(raw):
    return raw * 125 // 2


def temp_c(raw):
    return raw - TEMP_OFFSET


# ---- the other way: the byte that gives a wanted reading

def rev_word(rpm_wanted):
    return 0xFFFF if rpm_wanted <= 0 else max(229, min(0xFFFE, round(15000000 / rpm_wanted)))


def tps_raw(degrees):
    return min(range(256), key=lambda raw: (abs(throttle_tenths(raw) - degrees * 10), raw))


def battery_raw(volts):
    return max(0, min(255, round(volts / 0.0625)))


def temp_raw(celsius):
    return max(0, min(255, round(celsius) + TEMP_OFFSET))


def inj_word(milliseconds):
    return max(0, min(0xFFFF, round(milliseconds * 500)))


def advance_raw(degrees):
    return max(0, min(255, round(degrees * 2)))


# ---- the AiM stream: channel number, and what the box puts in it for the ECU's bytes

AIM = {"rpm": 1, "water": 17, "battery": 33, "throttle": 45, "air": 97, "lambda": 105}
AIM_UNITS = {"rpm": (1, "rpm"), "water": (0.1, "C"), "battery": (0.01, "V"), "throttle": (0.1, "deg"), "air": (0.1, "C"), "lambda": (0.001, "")}


def aim_expected(raw):
    """raw: {"rev": word, "tps": byte, "water": byte, "air": byte, "battery": byte}. What a logger should read."""
    return {
        "rpm": rpm(raw["rev"]),
        "throttle": throttle_tenths(raw["tps"]),
        "battery": battery_mv(raw["battery"]) // 10,
        "water": (temp_c(raw["water"]) + 100) * 10,
        "air": (temp_c(raw["air"]) + 100) * 10,
    }


# What the box's AiM test pattern holds (firmware/lib/m16box/m16_bench.h), and so what a logger must read.
PATTERN = dict(aim_expected({"rev": 5000, "tps": 100, "water": 135, "air": 78, "battery": 222}), **{"lambda": 1000})


def aim_words(name, value):
    """A channel's value as a person would say it."""
    step, unit = AIM_UNITS[name]
    if name in ("water", "air"):
        return "%.0f C" % (value * step - 100)
    if step == 1:
        return "%d %s" % (value, unit)
    return ("%.*f %s" % (len(str(step).split(".")[1]), value * step, unit)).strip()
