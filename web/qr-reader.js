// Process one bounded frame at a time. The pixels never leave this worker.
importScripts('./third-party/jsQR.js');
self.onmessage = ({data:{pixels, width, height}}) => {
  if (!Number.isInteger(width) || !Number.isInteger(height) ||
      Math.min(width, height) < 1 || Math.max(width, height) > 960 ||
      !(pixels instanceof Uint8ClampedArray) || pixels.length !== width * height * 4) {
    throw new Error('INVALID_CAMERA_FRAME');
  }
  const code = self.jsQR(pixels, width, height, {inversionAttempts:'attemptBoth'});
  self.postMessage(code?.data || '');
};
