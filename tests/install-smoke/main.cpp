// Link-only fixture. Synthetic readings; never upload this fixture to a robot.
#include "main.h"
#include "pluslib_extensions/auto_grab.hpp"
#include "pluslib_extensions/lift_calibration.hpp"
#if __has_include("pluslib/api.hpp")
#include "pluslib/api.hpp"
#endif

volatile int sampleMm = 55;
volatile bool grabResult = false;
volatile float heightResult = 0;
volatile float coreResult = 0;

void initialize() {
    pluslib_extensions::AutoGrab grab(60, 100, 2);
    grab.update(sampleMm);
    grabResult = grab.update(sampleMm);
    pluslib_extensions::LiftCalibration lift{500, 100, 16};
    heightResult = lift.height(sampleMm + 245).value_or(-1);
#if __has_include("pluslib/api.hpp")
    // Exercises a real native symbol if PlusLib is installed.
    const pluslib::Pose a(1, 2), b(3, 4);
    coreResult = (a + b).x;
#endif
}
void disabled() {}
void competition_initialize() {}
void autonomous() {}
void opcontrol() {}
