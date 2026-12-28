// Independent AutoGrab example. No actuators are commanded.
#include "pluslib_extensions/auto_grab.hpp"

// One detector per sensor: near mm, clear mm, consecutive fresh samples.
pluslib_extensions::AutoGrab pickup(60, 100, 3);

// Call only while armed and only for a new reading (e.g. sensor.get()).
// true is a one-time detection request. Your controller decides what to do.
bool updatePickupDetector(std::int32_t freshRangeMm) {
    return pickup.update(freshRangeMm);
}

// Call only after confirming that the area is clear.
void resetPickupAfterRelease() {
    pickup.reset();
}
