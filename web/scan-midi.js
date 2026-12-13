export const isBuddy = port => /CircuitBuddy FM-1/i.test(port?.name ?? "");
export const isRhythm = port => /Circuit[\s_-]*Rhythm/i.test(port?.name ?? "");
export const isScan = data => data.length === 3 && data[0] >> 4 === 11 && data[1] === 22;

export function forwardStart(source, output, data) {
  if (!isRhythm(source) || !isBuddy(output) || output.state !== "connected" || !isScan(data)) return;
  output.send(data);
}
