// Compile/link-only fixture. No motor or sensor objects are initialized.
#include "main.h"
#include "lemlib/api.hpp"
#if __has_include("pluslib/api.hpp")
#include "pluslib/api.hpp"
#endif
#if (defined(PLUSLIB_HAS_CUSTOM_MOTIONS) + 2 * defined(PLUSLIB_HAS_GAIN_SCHEDULING) + 4 * defined(PLUSLIB_HAS_WALL_LOCALIZATION)) != MARKET_TEST_MASK
#error Unexpected feature presence in native profile
#endif
static lemlib::Chassis* volatile target = nullptr;
void initialize() {}
void disabled() {}
void competition_initialize() {}
void opcontrol() {}
void autonomous(){
    auto* chassis=target;
    if (!chassis) return;
    chassis->moveToPoint(0, 12, 600);
    chassis->moveToPose(4, 24, 0, 1200);
    lemlib::PID fixed(8,0,4);
    volatile float sample=fixed.update(4);
#if defined(PLUSLIB_HAS_CUSTOM_MOTIONS)
    chassis->moveToPath({{0,12},{8,24,{.maxSpeed=45}}},1500);
    chassis->moveToPosePath({{8,30,pluslib::pose::natural},{14,36,90}},1600);
    chassis->moveToPoint(15,36,600,{.headingLock=true});
    chassis->moveDistance(-12,90,900,{},false,true);
#endif
#if defined(PLUSLIB_HAS_GAIN_SCHEDULING)
    const pluslib::GainSchedule gains({{0,8,0,4},{12,9,0,5}},pluslib::GainScheduleMode::MotionSetpoint);
    pluslib::PID pid(8,0,4,4,true,gains);
    pid.reset(6);
    sample = pid.update(4);
    chassis->lateralPID.setGainSchedule(gains);
    pluslib::ControllerSettings s(8,0,4,3,0.5f,100,1.5f,250,8,gains);
    sample = s.gainSchedule.gainsAt(3).kD;
#endif
#if defined(PLUSLIB_HAS_WALL_LOCALIZATION)
    pluslib::WallConfig cfg;
    cfg.sensors[0]={11,0,6,0,1};
    if (!pluslib::setConfig(cfg)) return;
    if (!pluslib::WallLocalization(true)) return;
    auto stats=pluslib::getWallStats();
    sample=static_cast<float>(stats.accepted[0]);
    (void)pluslib::WallLocalization(false);
#endif
    (void)sample;
}
