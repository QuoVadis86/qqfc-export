"""Read-only BlueStacks benchmark with optional HUD estimates. No saved images."""

import argparse
import asyncio
import ctypes
import json
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from winrt.windows.graphics.capture import Direct3D11CaptureFramePool as Pool
from winrt.windows.graphics.capture.interop import create_for_window
from winrt.windows.graphics.directx import DirectXPixelFormat
from winrt.windows.graphics.directx.direct3d11.interop import create_direct3d11_device
from winrt.windows.graphics.imaging import SoftwareBitmap
from winrt.windows.storage.streams import Buffer


def focus(serial):
    current = subprocess.check_output(
        ["adb", "-s", serial, "shell", "dumpsys window windows | grep mCurrentFocus"],
        timeout=4,
    )
    if b"com.tencent.tmgp.speedmobile/" not in current:
        raise RuntimeError("QQ Speed Mobile must be in the foreground")


def bluestacks(serial):
    handles = subprocess.check_output(
        [
            "powershell.exe",
            "-NoProfile",
            "-Command",
            "Get-Process -Name HD-Player | Select-Object -ExpandProperty MainWindowHandle",
        ],
        text=True,
        timeout=6,
    ).split()
    if len(handles) != 1:
        raise RuntimeError("Expected exactly one BlueStacks instance")
    hwnd = int(handles[0])
    if not hwnd or ctypes.windll.user32.IsIconic(ctypes.c_void_p(hwnd)):
        raise RuntimeError("Restore BlueStacks first")
    focus(serial)
    return hwnd


def summarize(data, elapsed, width, height):
    if len(data) < 3:
        raise RuntimeError("Too few frames to measure")
    d = np.array(data)

    def stats(values):
        return {
            k: round(float(v), 3)
            for k, v in zip(
                ("p50", "p95", "max"), np.percentile(values, [50, 95, 100]), strict=True
            )
        }

    return dict(
        window_px=[width, height],
        seconds=round(elapsed, 4),
        frames=len(data),
        delivered_fps=round(len(data) / elapsed, 2),
        center_changes_over_1pct=int(np.count_nonzero(d[:, 5] > 0.01)),
        center_changes_per_second=round(float(np.count_nonzero(d[:, 5] > 0.01)) / elapsed, 2),
        center_std_p50=round(float(np.median(d[:, 4])), 3),
        receive_before_timestamp=int(np.count_nonzero(d[:, 1] < 0)),
        ready_before_timestamp=int(np.count_nonzero(d[:, 3] < 0)),
        frame_copy_ms=stats(d[:, 2]),
        ready_interval_ms=stats(np.diff(d[:, 6]) * 1000),
        system_time_to_cpu_ms=stats(d[:, 3]),
    )


async def measure(seconds, serial, *, speed_out=None, hud_out=None, run_id=None):
    if speed_out is not None and hud_out is not None:
        raise ValueError("Select one output")
    output = hud_out or speed_out
    if output is not None:
        if not run_id or not run_id.strip() or output.exists() or not output.parent.is_dir():
            raise ValueError("Use a new output path in an existing directory and supply --run-id")
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from qqfc.observation.hud_boost import BOOST_FIELDS, hud_state, read_hud
        from qqfc.observation.hud_speed import read_speed, speed_state

    readings = []
    read_ms = []
    hwnd = bluestacks(serial)
    item = create_for_window(hwnd)
    size = item.size
    device = create_direct3d11_device()
    pool = Pool.create_free_threaded(
        device, DirectXPixelFormat.B8_G8_R8_A8_UINT_NORMALIZED, 2, size
    )
    session = pool.create_capture_session(item)
    data = []
    clock = time.perf_counter
    try:
        session.is_cursor_capture_enabled = False
        buf = Buffer(size.width * size.height * 4)
        session.start_capture()
        start = clock()
        prev = None
        check = None
        next_check = start + 1
        while clock() - start < seconds:
            if check is not None and check.done():
                check.result()
                check = None
            if clock() >= next_check and check is None:
                check = asyncio.create_task(asyncio.to_thread(focus, serial))
                next_check = clock() + 1
            frame = pool.try_get_next_frame()
            if frame is None:
                await asyncio.sleep(0.001)
                continue
            try:
                received = clock()
                t = frame.system_relative_time.total_seconds()
                if frame.content_size != size:
                    raise RuntimeError("Window size changed")
                bmp = await SoftwareBitmap.create_copy_from_surface_async(frame.surface)
                try:
                    bmp.copy_to_buffer(buf)
                    img = np.frombuffer(buf, np.uint8).reshape(size.height, size.width, 4)
                    ready = clock()
                    if output is not None:
                        estimates = read_hud(img) if hud_out else (read_speed(img),)
                        done = clock()
                        make_state = hud_state if hud_out else speed_state
                        read_ms.append((done - ready) * 1000)
                        readings.append(
                            make_state(
                                *estimates,
                                run_id=run_id,
                                seq=len(readings),
                                source_ns=round(t * 1e9),
                                received_ns=round(received * 1e9),
                                ready_ns=round(done * 1e9),
                            )
                        )
                    sample = img[
                        size.height // 4 : 3 * size.height // 4 : 12,
                        size.width // 4 : 3 * size.width // 4 : 12,
                        :3,
                    ].copy()
                    change = 0 if prev is None else np.mean(np.any(prev != sample, axis=2))
                    prev = sample
                    data.append(
                        [
                            t,
                            (received - t) * 1000,
                            (ready - received) * 1000,
                            (ready - t) * 1000,
                            float(sample.std()),
                            float(change),
                            ready,
                        ]
                    )
                finally:
                    bmp.close()
            finally:
                frame.close()
        elapsed = clock() - start
        if check is not None:
            await check
    finally:
        session.close()
        pool.close()
        device.close()
    focus(serial)
    result = summarize(data, elapsed, size.width, size.height)
    if output is not None:
        with output.open("x", encoding="utf8") as stream:
            for state in readings:
                stream.write(state.to_json() + "\n")
        values = [s.fields["motion.hud_kmh"].value for s in readings]
        result["speed_estimates"] = sum(v is not None for v in values)
        result["speed_unknown"] = values.count(None)
        key = "hud_read_ms_p95" if hud_out else "speed_read_ms_p95"
        result[key] = round(float(np.percentile(read_ms, 95)), 3)
        if hud_out:
            result["boost_estimates"] = {
                key: sum(s.fields[key].value is not None for s in readings) for key in BOOST_FIELDS
            }
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--serial", default="emulator-5554")
    cli.add_argument("--seconds", type=int, default=5, choices=range(1, 31))
    cli.add_argument("--run-id")
    out = cli.add_mutually_exclusive_group()
    out.add_argument("--speed-out", type=Path, help="Speed only, new JSONL file, requires --run-id")
    out.add_argument(
        "--hud-out", type=Path, help="Speed and boost HUD, new JSONL file, requires --run-id"
    )
    args = cli.parse_args()
    print(
        json.dumps(
            asyncio.run(
                measure(
                    args.seconds,
                    args.serial,
                    speed_out=args.speed_out,
                    hud_out=args.hud_out,
                    run_id=args.run_id,
                )
            ),
            indent=2,
        )
    )
