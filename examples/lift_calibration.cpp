// Independent LiftCalibration example. No actuators are commanded.
#include "pluslib_extensions/lift_calibration.hpp"

// Bottom range, top range (mm), vertical travel (inches).
const pluslib_extensions::LiftCalibration lift{500, 100, 16.0f};

// Check the optional before using the estimate in any control decision.
std::optional<float> measuredLiftHeight(std::int32_t rawRangeMm) {
    return lift.height(rawRangeMm);
}
