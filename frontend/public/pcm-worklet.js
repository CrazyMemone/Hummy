class PCMCaptureProcessor extends AudioWorkletProcessor {
  process(inputs) {
    const input = inputs[0];
    if (!input || input.length === 0) return true;
    const channel = input[0];
    if (!channel || channel.length === 0) return true;
    const copy = new Float32Array(channel);
    this.port.postMessage(copy.buffer, [copy.buffer]);
    return true;
  }
}

registerProcessor("pcm-capture", PCMCaptureProcessor);
