import * as ort from 'onnxruntime-web/webgpu';

export class PersonDetector {
  async load(base) {
    ort.env.wasm.wasmPaths = `${base}vendor/`;
    ort.env.wasm.numThreads = 1;
    ort.env.wasm.proxy = false;
    let gpu;
    try { gpu = globalThis.navigator?.gpu && await navigator.gpu.requestAdapter(); } catch { /* CPU fallback */ }
    const options = {executionProviders: gpu ? ['webgpu', 'wasm'] : ['wasm'], graphOptimizationLevel: 'all'};
    // Dynamic NMS in the desktop model requires the WASM fallback. Probe the
    // complete graph before selecting WebGPU rather than assuming GPU support.
    this.backend = gpu ? 'WebGPU' : 'WASM';
    try { this.session = await ort.InferenceSession.create(`${base}models/person.onnx`, options); }
    catch (error) {
      if (!gpu) throw error;
      this.backend = 'WASM';
      try { this.session = await ort.InferenceSession.create(`${base}models/person.onnx`, {...options, executionProviders: ['wasm']}); }
      catch (fallback) { throw new Error(`${error}; CPU fallback: ${fallback}`); }
    }
    this.canvas = new OffscreenCanvas(640, 640);
    this.ctx = this.canvas.getContext('2d', {willReadFrequently: true});
  }

  async detect(bitmap, width, height) {
    const scale = Math.min(640 / width, 640 / height);
    const nw = Math.round(width * scale), nh = Math.round(height * scale);
    this.ctx.fillStyle = 'rgb(114 114 114)';
    this.ctx.fillRect(0, 0, 640, 640);
    this.ctx.drawImage(bitmap, 0, 0, nw, nh);
    const rgba = this.ctx.getImageData(0, 0, 640, 640).data;
    const input = new Float32Array(3 * 640 * 640), plane = 640 * 640;
    for (let i = 0; i < plane; i++) {
      input[i] = (rgba[i * 4 + 2] - 103.53) / 57.375;
      input[i + plane] = (rgba[i * 4 + 1] - 116.28) / 57.12;
      input[i + plane * 2] = (rgba[i * 4] - 123.675) / 58.395;
    }
    const tensor = new ort.Tensor('float32', input, [1, 3, 640, 640]);
    let output;
    try {
      output = await this.session.run({[this.session.inputNames[0]]: tensor});
      const dets = output.dets, labels = output.labels, masks = output.masks;
      if (!dets || !labels || !masks) throw new Error('Model trả kết quả không hợp lệ.');
      const n = labels.data.length;
      const mh = masks.dims.at(-2), mw = masks.dims.at(-1);
      const people = [];
      let highConfidence = 0;
      for (let i = 0; i < n; i++) {
        const score = dets.data[i * 5 + 4];
        if (score >= .3) highConfidence++;
        if (Number(labels.data[i]) !== 0 || score < .3) continue;
        const mask = new Uint8Array(width * height);
        let area = 0;
        for (let y = 0; y < height; y++) {
          const sy = Math.min(mh - 1, Math.floor(y * nh / height));
          for (let x = 0; x < width; x++) {
            const sx = Math.min(mw - 1, Math.floor(x * nw / width));
            // A slightly generous binary mask protects hair and fingers.
            const value = masks.data[i * mh * mw + sy * mw + sx] > .25 ? 1 : 0;
            mask[y * width + x] = value; area += value;
          }
        }
        if (area < 32) continue;
        const box = Array.from(dets.data.slice(i * 5, i * 5 + 4), v => v / scale);
        if (box.some(v => !Number.isFinite(v))) continue;
        if (people.some(p => p.box.every((v, j) => Math.abs(v - box[j]) < 4) &&
          mask.reduce((sum, v, j) => sum + (v && p.mask[j] ? 1 : 0), 0) / Math.min(area, p.area) > .98)) continue;
        people.push({mask, area, box, score});
      }
      return {people, limited: highConfidence >= 20};
    } finally {
      tensor.dispose();
      if (output) for (const tensor of Object.values(output)) tensor.dispose();
    }
  }
  async close() { await this.session?.release(); }
}
