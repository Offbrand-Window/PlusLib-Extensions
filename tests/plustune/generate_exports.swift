import Foundation

@main struct GenerateExports {
    static func main() throws {
        let out = URL(fileURLWithPath: CommandLine.arguments[1])
        let g = Gains(kp: 8.15, ki: 0.015, kd: 24)
        for axis in Axis.allCases {
            for mode in TuningMode.allCases {
                let request = TuneRequest(mode: mode, targets: [12,24], maxVelocity: 48,
                    timeConstant: 0.2, deadzone: 4, dt: 0.01, maxOutput: 88, duration: 4,
                    initial: g, budget: 32)
                let result = TuneResult(knots: [Knot(setpoint:12,kp:8.1,ki:0.01,kd:16),Knot(setpoint:24,kp:5.2,ki:0.012,kd:34)],
                    trials: [], evaluations: 32, baselineScore: 9, score: 4, warning: "")
                let s = Session(axis:axis,source:"synthetic export fixture",request:request,result:result)
                try s.cpp().write(to:out.appendingPathComponent("swift-\(axis.rawValue)-\(mode.rawValue).cpp"),atomically:true,encoding:.utf8)
            }
        }
    }
}
