"""只读抽查相机参考声与成片第一条音轨的时间差，不判口型或剪辑内容。"""

from pathlib import Path
import subprocess

import numpy as np
from scipy.signal import butter, correlate, sosfilt


RATE = 16000
BAND = butter(3, [150, 3600], btype="bandpass", fs=RATE, output="sos")


def _window(path, start, duration):
    # 按容器时间独立取窗。裸 PCM 从零计时会忽略相机音轨首帧偏移和中途跳点。
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-protocol_whitelist", "file",
           "-ss", f"{start:.9f}", "-i", str(Path(path).resolve()), "-map", "0:a:0",
           "-t", f"{duration:.9f}", "-ac", "1", "-ar", str(RATE), "-f", "f32le", "pipe:1"]
    data = subprocess.run(cmd, capture_output=True)
    if data.returncode:
        return None
    samples = np.frombuffer(data.stdout, dtype="<f4")
    # 仅容许重采样取整，不补零或把两边截到较短的一边。
    if abs(samples.size - round(duration * RATE)) > 1 or not np.isfinite(samples).all():
        return None
    wave = sosfilt(BAND, samples - samples.mean())
    rms = np.sqrt(np.mean(wave ** 2))
    return wave / rms if rms >= 0.0001 else None


def measure(reference, result, points):
    """points 为 (参考起秒, 结果起秒, 窗长秒)。建议在同一保留段取 3–4 秒。

    正残差表示结果声晚。ok 仅表示该窗残差在 ±20 ms 内。证据不足返回 uncertain。
    以 FFmpeg 默认解码时间轴为准。多段 MP4 编辑列表有时间重叠时需另核映射。
    """
    rows = []
    for ref, out, duration in points:
        row = dict(reference_sec=ref, result_sec=out, residual_ms=None,
                   correlation=None, status="uncertain")
        rows.append(row)
        if not np.isfinite([ref, out, duration]).all() or min(ref, out) < 0 or duration < 0.5:
            continue
        x = _window(reference, ref, duration)
        y = _window(result, out, duration)
        if x is None or y is None:
            continue
        scores = abs(correlate(y, x, method="fft")) / np.sqrt(x.size * y.size)
        peak = int(scores.argmax())
        lag = peak - (x.size - 1)
        score = float(scores[peak])
        row["correlation"] = round(score, 4)
        # 弱相关、重合不到四分之三、相隔 10 ms 仍有相近峰值时不判同步。
        if score < 0.3 or abs(lag) > min(x.size, y.size) // 4:
            continue
        scores[peak - RATE // 100:peak + RATE // 100 + 1] = 0
        if scores.max() > 0.85 * score:
            continue
        row["residual_ms"] = lag * 1000 / RATE
        row["status"] = "ok" if abs(row["residual_ms"]) <= 20 else "offset"
    return rows
