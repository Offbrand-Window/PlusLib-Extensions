#include <pluslib_extensions/auto_grab.hpp>
#include <pluslib_extensions/lift_calibration.hpp>

#include <cassert>
#include <cmath>
#include <cstdint>
#include <limits>

using pluslib_extensions::AutoGrab;
using pluslib_extensions::LiftCalibration;

static void grabChecks() {
    AutoGrab grab(60, 100);
    // Three fresh valid samples are required and a bad sample interrupts the count.
    assert(!grab.update(60));
    assert(!grab.update(55));
    assert(!grab.update(9999));
    assert(!grab.update(60));
    assert(!grab.update(60));
    assert(grab.update(60));
    // Latched until three valid clear readings, not intermediate or missing ones.
    for (int mm : {20, 60, 61, 99, 9999, -1, 20}) assert(!grab.update(mm));
    assert(!grab.update(100));
    assert(!grab.update(100));
    assert(!grab.update(99));
    assert(!grab.update(100));
    assert(!grab.update(100));
    assert(!grab.update(100));
    assert(!grab.update(60));
    assert(!grab.update(60));
    assert(grab.update(60));
    grab.reset();
    assert(!grab.update(59));
    assert(!grab.update(59));
    assert(grab.update(59));

    AutoGrab one(20, 2000, 1);
    assert(!one.update(19));
    assert(one.update(20));
    assert(!one.update(2001));
    assert(!one.update(20));
    assert(!one.update(2000));
    assert(one.update(20));

    // Invalid settings remain inactive, including extreme integer values.
    AutoGrab invalid[] = {{19, 100, 1}, {20, 20, 1}, {20, 2001, 1},
                          {100, 60, 1}, {60, 100, 0},
                          {std::numeric_limits<int>::min(), 100, 1},
                          {60, std::numeric_limits<int>::max(), 1}};
    for (auto& bad : invalid) {
        assert(!bad.update(20));
        assert(!bad.update(60));
        bad.reset();
        assert(!bad.update(20));
    }
}

static void heightChecks() {
    LiftCalibration defaultConfig;
    assert(!defaultConfig.height(100));
    const LiftCalibration up{100, 500, 16}, down{500, 100, 16};
    assert(up.height(100) == 0 && up.height(300) == 8 && up.height(500) == 16);
    assert(down.height(500) == 0 && down.height(300) == 8 && down.height(100) == 16);
    for (int mm : {19, 20, 99, 501, 2000, 2001, 9999,
                   std::numeric_limits<int>::min(), std::numeric_limits<int>::max()}) {
        assert(!up.height(mm));
        assert(!down.height(mm));
    }
    const LiftCalibration fullSensorRange{20, 2000, 4};
    assert(fullSensorRange.height(20) == 0);
    assert(fullSensorRange.height(2000) == 4);
    assert(!fullSensorRange.height(19) && !fullSensorRange.height(2001));

    const LiftCalibration invalid[] = {{100, 100, 10}, {19, 500, 10}, {500, 2001, 10},
                                       {100, 500, 0}, {100, 500, -1},
                                       {100, 500, std::numeric_limits<float>::infinity()},
                                       {100, 500, std::numeric_limits<float>::quiet_NaN()}};
    for (const auto& bad : invalid) assert(!bad.height(300));
}

int main() {
    grabChecks();
    heightChecks();
}
