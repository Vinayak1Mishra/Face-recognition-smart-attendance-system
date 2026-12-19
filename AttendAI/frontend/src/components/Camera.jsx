import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from 'react';

const COLORS = {
  matched: '#3ddc97', match: '#3ddc97', unknown: '#ff6b81', no_match: '#ff6b81',
  ambiguous: '#ffc857', low_quality: '#8c95b8', detected: '#6ee7c8',
};

/** Webcam preview (mirrored like a mirror) with a drawing layer for face boxes.
 *  capture() returns a JPEG data URL of the UN-mirrored frame, which is what the server analyses. */
const Camera = forwardRef(function Camera({ onReady, children }, ref) {
  const video = useRef(null);
  const overlay = useRef(null);
  const work = useRef(null);
  const stream = useRef(null);
  const ready = useRef(false);
  const [state, setState] = useState('starting');
  const [error, setError] = useState('');
  const [ratio, setRatio] = useState(4 / 3);

  useEffect(() => {
    let dead = false;
    (async () => {
      try {
        if (!navigator.mediaDevices?.getUserMedia) throw new Error('This browser cannot use a camera here. Use HTTPS or localhost.');
        const s = await navigator.mediaDevices.getUserMedia({ video: { width: { ideal: 960 }, height: { ideal: 720 }, facingMode: 'user' }, audio: false });
        if (dead) { s.getTracks().forEach((t) => t.stop()); return; }
        stream.current = s;
        video.current.srcObject = s;
        await video.current.play();
        const { videoWidth: w, videoHeight: h } = video.current;
        if (w && h) setRatio(w / h);
        ready.current = true;
        setState('ready');
        onReady && onReady();
      } catch (e) {
        if (dead) return;
        setState('error');
        setError(e.name === 'NotAllowedError' ? 'Camera permission is blocked. Allow the camera in the address bar, then reload.'
          : e.name === 'NotFoundError' ? 'No camera was found on this device.' : (e.message || 'The camera could not be started.'));
      }
    })();
    return () => { dead = true; ready.current = false; stream.current?.getTracks().forEach((t) => t.stop()); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useImperativeHandle(ref, () => ({
    isReady: () => ready.current,
    capture(maxW = 640, quality = 0.82) {
      const v = video.current;
      if (!ready.current || !v || !v.videoWidth) return null;
      const scale = Math.min(1, maxW / v.videoWidth);
      const c = work.current || (work.current = document.createElement('canvas'));
      c.width = Math.round(v.videoWidth * scale);
      c.height = Math.round(v.videoHeight * scale);
      c.getContext('2d').drawImage(v, 0, 0, c.width, c.height);
      return c.toDataURL('image/jpeg', quality);
    },
    clear() {
      const o = overlay.current;
      if (o) o.getContext('2d').clearRect(0, 0, o.width, o.height);
    },
    draw(faces, label) {
      const o = overlay.current;
      if (!o) return;
      const box = o.getBoundingClientRect();
      const dpr = window.devicePixelRatio || 1;
      o.width = Math.round(box.width * dpr);
      o.height = Math.round(box.height * dpr);
      const g = o.getContext('2d');
      g.scale(dpr, dpr);
      g.clearRect(0, 0, box.width, box.height);
      g.lineWidth = 3;
      g.font = '600 14px system-ui, sans-serif';
      (faces || []).forEach((f) => {
        const [bx, by, bw, bh] = f.box;
        const x = (1 - (bx + bw)) * box.width;       // preview is mirrored, so mirror the box too
        const y = by * box.height, w = bw * box.width, h = bh * box.height;
        const col = COLORS[f.decision] || COLORS.detected;
        g.strokeStyle = col;
        g.strokeRect(x, y, w, h);
        const text = label ? label(f) : '';
        if (text) {
          const tw = g.measureText(text).width + 14;
          const ty = y > 26 ? y - 24 : y + h + 2;
          g.fillStyle = col;
          g.fillRect(x - 1, ty, tw, 22);
          g.fillStyle = '#06121a';
          g.fillText(text, x + 6, ty + 16);
        }
      });
    },
  }), []);

  return (
    <div className="cam" style={{ aspectRatio: String(ratio) }}>
      <video ref={video} muted playsInline className="mirror" />
      <canvas ref={overlay} className="overlay" />
      {state === 'starting' && <div className="cam-msg">Starting camera…</div>}
      {state === 'error' && <div className="cam-msg error">{error}</div>}
      {children}
    </div>
  );
});

export default Camera;
