/** Prefer the platform detector. A local worker covers missing/unsupported QR codecs. */
export function cameraAvailable() {
  return !!navigator.mediaDevices?.getUserMedia &&
    (typeof globalThis.BarcodeDetector === 'function' || typeof globalThis.Worker === 'function');
}

export function cameraReader() {
  let native, worker, context, pending, stopped = false;
  try {
    if (typeof BarcodeDetector === 'function') native = new BarcodeDetector({formats:['qr_code']});
  } catch { /* An available detector may not support QR on this platform. */ }

  function finish(error, raw) {
    if (!pending) return;
    clearTimeout(pending.timer);
    const {resolve, reject} = pending;
    pending = null;
    if (error) reject(error);
    else resolve(raw ? [{rawValue:raw}] : []);
  }

  function local(video) {
    if (!video.videoWidth || !video.videoHeight) return [];
    if (!worker) {
      context = document.createElement('canvas').getContext('2d', {willReadFrequently:true});
      if (!context) throw new Error('QR_CANVAS_UNAVAILABLE');
      worker = new Worker(new URL('./qr-reader.js', import.meta.url));
      worker.onmessage = event => finish(null, event.data);
      worker.onerror = () => finish(new Error('QR_READER_UNAVAILABLE'));
      worker.onmessageerror = worker.onerror;
    }
    const scale = Math.min(1, 960 / Math.max(video.videoWidth, video.videoHeight));
    const width = Math.max(1, Math.round(video.videoWidth * scale));
    const height = Math.max(1, Math.round(video.videoHeight * scale));
    const canvas = context.canvas;
    if (canvas.width !== width || canvas.height !== height) {
      canvas.width = width;
      canvas.height = height;
    }
    context.drawImage(video, 0, 0, width, height);
    const pixels = context.getImageData(0, 0, width, height).data;
    context.clearRect(0, 0, width, height);
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => finish(new Error('QR_READER_TIMEOUT')), 5000);
      pending = {resolve, reject, timer};
      worker.postMessage({pixels, width, height}, [pixels.buffer]);
    });
  }

  return {
    async detect(video) {
      if (stopped || pending) return [];
      if (native) {
        try { return await native.detect(video); }
        catch {
          if (stopped || video.readyState < 2) return [];
          native = null;
        }
      }
      return local(video);
    },
    close() {
      stopped = true;
      worker?.terminate();
      finish(null, '');
      if (context) context.canvas.width = 0;
      native = worker = context = null;
    }
  };
}
