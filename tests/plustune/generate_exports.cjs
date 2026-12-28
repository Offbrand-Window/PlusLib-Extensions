const vm = require("vm"), fs = require("fs"), path = require("path");
const [src, out] = process.argv.slice(2);
const text = fs.readFileSync(src, "utf8");
function slice(a,b) {
    const start=text.indexOf(a), stop=text.indexOf(b,start);
    if(start<0 || stop<=start) throw new Error("Portable exporter source changed: "+a);
    return text.slice(start,stop);
}
const box=vm.createContext({});
vm.runInContext(slice("  const axes =","  let axis =")+"\n"+slice("  function f(value)","  function csv(s)"),box);
for(const axis of ["angle","distance","mechanism"]) for(const mode of ["static","motionSetpoint","errorMagnitude"]) {
    const knots=[{setpoint:12,kp:8.1,ki:.01,kd:16},{setpoint:24,kp:5.2,ki:.012,kd:34}];
    const cpp=box.cpp({axis,request:{mode,initial:{kp:8.15,ki:.015,kd:24},maxOutput:88},result:{knots}});
    fs.writeFileSync(path.join(out,`portable-${axis}-${mode}.cpp`),cpp);
}
