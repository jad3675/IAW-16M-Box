// Which gear the bike is in, from engine speed and GPS road speed. The ECU cannot say: it has no
// speed input and no gear switch. In any one gear with the clutch out, rpm per km/h is a constant,
// so riding leaves one sharp peak per gear in a histogram of that ratio.
//
// A port of the app's core/.../Gear.kt, line for line where it matters: the same bins, the same
// seeds, the same fitting and the same tolerances, so that the box, the app and the log viewer
// (docs/gear.js) call the same gear on the same ride. firmware/host/extra_test.cpp rides the
// app's own test road and compares the histogram's answers with the viewer's.
#pragma once
#include <math.h>
#include <stdint.h>

namespace m16 {
namespace gear {

constexpr int MAX_GEARS = 6;

/** A gearbox as the factory lists it. Only ever a starting point: what the ride shows takes over. */
struct Gearbox {
    const char* name;
    double primary;
    double gears[MAX_GEARS];    // internal ratios, first gear first
    uint8_t front, rear;        // sprocket teeth as it left the factory
    double tyreM;               // rolling circumference of the rear tyre, metres

    /** Expected rpm per km/h in each gear, first gear first, with these sprockets. */
    void ratios(int frontTeeth, int rearTeeth, double out[MAX_GEARS]) const {
        for (int i = 0; i < MAX_GEARS; i++) out[i] = primary * gears[i] * rearTeeth / frontTeeth * (1000.0 / 60.0) / tyreM;
    }
};

#define M16_WIDE {37.0 / 15, 30.0 / 17, 27.0 / 20, 24.0 / 22, 23.0 / 24, 24.0 / 28}
#define M16_CLOSE {37.0 / 15, 30.0 / 17, 28.0 / 20, 26.0 / 22, 24.0 / 23, 23.0 / 24}
/** The gearboxes on file, in the order the app lists them. Index 0 is "none": learn from the ride alone. */
constexpr Gearbox GEARBOXES[] = {
    {"916", 62.0 / 31, M16_WIDE, 15, 36, 1.95},
    {"748", 62.0 / 31, M16_CLOSE, 14, 38, 1.95},
    {"996", 59.0 / 32, M16_WIDE, 15, 36, 1.95},
};
#undef M16_WIDE
#undef M16_CLOSE
constexpr int GEARBOX_COUNT = int(sizeof GEARBOXES / sizeof GEARBOXES[0]);

/** A histogram of rpm per km/h, and the gears read out of it. */
class Model {
public:
    static constexpr int BINS = 400;        // 10 to 535 rpm per km/h in 1 % steps

    Model() {}
    Model(const double* seeds, int n) { seed(seeds, n); }

    /** Starts again, from these expected ratios (first gear first) or from nothing. */
    void seed(const double* seeds, int n) {
        for (int i = 0; i < BINS; i++) h_[i] = 0;
        total_ = 0;
        nSeeds_ = n < 0 ? 0 : n > MAX_GEARS ? MAX_GEARS : n;
        for (int i = 0; i < nSeeds_; i++) seeds_[i] = ratios_[i] = seeds[i];
        n_ = nSeeds_;
    }

    int total() const { return total_; }
    int count() const { return n_; }
    /** rpm per km/h of gear [i] (0 for first) as known so far. */
    double ratio(int i) const { return ratios_[i]; }

    void add(double r) {
        int b = binOf(r);
        if (b < 0 || b >= BINS) return;
        h_[b] += 1.0f;
        total_++;
    }

    /** Works the gears out again from everything added so far. */
    void solve() {
        if (total_ < 6) return;
        if (nSeeds_ > 0) {
            // One factor covers what the seeds get wrong together: tyre size, a sprocket, the
            // primary drive. The factor that puts the most gears on a peak wins; with nothing to
            // choose between two, the one nearer to no change.
            double best = 1.0, bestScore = -1.0;
            for (int k = -32; k <= 32; k++) {
                double s = exp(k * 0.005);
                double score = -fabs(double(k)) * 0.02;
                // the square root, so an hour on the motorway in top does not outvote three other gears
                for (int i = 0; i < nSeeds_; i++) score += sqrt(mass(seeds_[i] * s, 2));
                if (score > bestScore) { bestScore = score; best = s; }
            }
            for (int i = 0; i < nSeeds_; i++) ratios_[i] = centre(seeds_[i] * best, 3, 4.0);
            n_ = nSeeds_;
            return;
        }
        double least = total_ * 0.03 > 4.0 ? total_ * 0.03 : 4.0;
        // every bin that tops its neighbourhood and has enough behind it is a gear; the heaviest six are kept
        constexpr int PEAKS = BINS / 7 + 1;                      // tops are at least seven bins apart
        double peak[PEAKS], weight[PEAKS];
        int nPeaks = 0;
        for (int i = 0; i < BINS && nPeaks < PEAKS; i++) {
            double mi = smooth(i);
            if (mi < least) continue;
            bool top = true;
            for (int j = lo(i - 6); j <= hi(i + 6) && top; j++) {
                double mj = smooth(j);
                if (mj > mi || (mj == mi && j < i)) top = false;
            }
            if (!top) continue;
            peak[nPeaks] = centre(exp(LO() + STEP() * (i + 0.5)), 3, 1.0);
            weight[nPeaks++] = mi;
        }
        double found[MAX_GEARS];
        int nFound = 0;
        for (; nFound < MAX_GEARS; nFound++) {                   // heaviest first; of two as heavy, the earlier
            int pick = -1;
            for (int k = 0; k < nPeaks; k++) if (weight[k] >= 0 && (pick < 0 || weight[k] > weight[pick])) pick = k;
            if (pick < 0) break;
            found[nFound] = peak[pick];
            weight[pick] = -1;
        }
        for (int a = 1; a < nFound; a++) {                       // first gear (the largest ratio) first
            double v = found[a];
            int b = a - 1;
            for (; b >= 0 && found[b] < v; b--) found[b + 1] = found[b];
            found[b + 1] = v;
        }
        for (int i = 0; i < nFound; i++) ratios_[i] = found[i];
        n_ = nFound;
    }

    /** 1 for first gear and so on, or 0 if r is not close enough to any gear to say. */
    int classify(double r) const {
        int best = -1;
        double bestD = 1e300;
        for (int i = 0; i < n_; i++) {
            double d = fabs(log(r / ratios_[i]));
            if (d < bestD) { bestD = d; best = i; }
        }
        if (best < 0) return 0;
        double tol = 0.06;
        if (best > 0) tol = fmin(tol, 0.45 * fabs(log(ratios_[best - 1] / ratios_[best])));
        if (best < n_ - 1) tol = fmin(tol, 0.45 * fabs(log(ratios_[best] / ratios_[best + 1])));
        return bestD <= tol ? best + 1 : 0;
    }

private:
    float h_[BINS] = {};                     // whole numbers, so a float holds them exactly
    int total_ = 0;
    double seeds_[MAX_GEARS] = {}, ratios_[MAX_GEARS] = {};
    int nSeeds_ = 0, n_ = 0;

    static double LO() { return log(10.0); }
    static double STEP() { return log(1.01); }
    static int lo(int i) { return i < 0 ? 0 : i; }
    static int hi(int i) { return i > BINS - 1 ? BINS - 1 : i; }
    static int binOf(double r) { return r > 0 ? int(floor((log(r) - LO()) / STEP())) : -1; }

    double mass(double r, int spread) const {
        int b = binOf(r);
        double m = 0;
        for (int i = lo(b - spread); i <= hi(b + spread); i++) m += h_[i];
        return m;
    }
    double smooth(int i) const {
        double m = 0;
        for (int j = lo(i - 2); j <= hi(i + 2); j++) m += h_[j];
        return m;
    }
    /** The weighted centre of what lies within [spread] bins of r, or r itself if too little does. */
    double centre(double r, int spread, double least) const {
        int b = binOf(r);
        double m = 0, s = 0;
        for (int i = lo(b - spread); i <= hi(b + spread); i++) { m += h_[i]; s += h_[i] * (i + 0.5); }
        return m >= least ? exp(LO() + STEP() * s / m) : r;
    }
};

/**
 * The gear as the ride goes. Fed every ECU sample and every GPS fix; a fix is compared with the
 * engine speed of the moment it describes, which is [lagS] before it arrived. Two fixes in a row
 * must agree before a gear is believed, so a slipping clutch and the moment of a gear change say
 * nothing. A gear is dropped as soon as a fix does not fit it, and when nothing has agreed with it
 * for a while. So after a change the reading goes blank and comes back a second or two later.
 */
class Tracker {
public:
    static constexpr double MIN_KMH = 15.0;    // below this GPS speed is mostly noise
    static constexpr double MIN_RPM = 1800.0;  // below this the clutch is probably in and the engine idling

    explicit Tracker(Model& model, double lagS = 0.3) : model_(model), lagS_(lagS) {}

    /** 1 to 6, or 0 when there is no saying: no speed, too slow, clutch in, between gears. */
    int gear() const { return gear_; }

    /** Forgets the ride so far, for when the gearbox settings change. The model is the caller's to reseed. */
    void reset() { head_ = count_ = 0; lastFixAt_ = -1e300; lastRatio_ = NAN; agreedAt_ = -1e300; sinceSolve_ = 0; gear_ = 0; }

    void sample(double timeS, int rpm) {
        now_ = timeS;
        times_[head_] = timeS;
        rpms_[head_] = uint16_t(rpm < 0 ? 0 : rpm > 65535 ? 65535 : rpm);
        head_ = (head_ + 1) % RING;
        if (count_ < RING) count_++;
        if (gear_ != 0 && timeS - agreedAt_ > HOLD_S) gear_ = 0;
    }

    /** A new GPS fix: when it arrived, on the same clock as [sample], and the speed it gave. */
    void fix(double fixTimeS, double kmh) {
        if (fixTimeS - lastFixAt_ < 0.2) return;           // the same fix seen again
        double gap = fixTimeS - lastFixAt_;
        lastFixAt_ = fixTimeS;
        double rpm = 0;
        if (!rpmAt(fixTimeS - lagS_, rpm) || kmh < MIN_KMH || rpm <= 0) {
            lastRatio_ = NAN;
            gear_ = 0;                                     // nothing is held over a stop
            return;
        }
        double r = rpm / kmh;
        bool steady = !isnan(lastRatio_) && gap < HOLD_S && fabs(log(r / lastRatio_)) < STEADY;
        lastRatio_ = r;
        if (steady && rpm >= MIN_RPM) {
            model_.add(r);
            if (++sinceSolve_ >= 5) { sinceSolve_ = 0; model_.solve(); }
        }
        int g = model_.classify(r);
        if (steady && g != 0) {
            gear_ = g;
            agreedAt_ = now_;
        } else if (g != gear_) {
            gear_ = 0;                                     // this fix does not fit the gear on show: mid-change, or slipping
        }
    }

private:
    static constexpr int RING = 256;                       // eight seconds of samples at the ECU's thirty a second
    static constexpr double STEADY = 0.04, HOLD_S = 2.5;

    Model& model_;
    const double lagS_;
    double times_[RING] = {};
    uint16_t rpms_[RING] = {};
    int head_ = 0, count_ = 0;
    double lastFixAt_ = -1e300, lastRatio_ = NAN, agreedAt_ = -1e300, now_ = 0;
    int sinceSolve_ = 0, gear_ = 0;

    bool rpmAt(double t, double& out) const {
        if (count_ == 0) return false;
        bool have = false;
        double prevT = 0, prevR = 0;
        for (int k = 0; k < count_; k++) {                 // oldest first
            int i = (head_ - count_ + k + RING) % RING;
            double ti = times_[i];
            if (ti >= t) {
                if (!have) { out = rpms_[i]; return true; }
                double span = ti - prevT;
                double f = (t - prevT) / (span < 1e-6 ? 1e-6 : span);
                out = prevR + (rpms_[i] - prevR) * f;
                return true;
            }
            have = true; prevT = ti; prevR = rpms_[i];
        }
        out = prevR;
        return true;
    }
};

}  // namespace gear
}  // namespace m16
