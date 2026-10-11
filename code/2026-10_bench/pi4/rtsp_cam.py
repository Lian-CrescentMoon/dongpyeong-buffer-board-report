#!/usr/bin/env python3
"""Pi 4 = network camera for the Dongpyeong buffer-board bench.

Serves the NoIR V2 camera as H.264 over RTSP, like a real IP camera:
    rtsp://<CAM_BIND>:<CAM_PORT>/cam
It binds only to the camera-network address so the stream is not exposed on Wi-Fi.
Settings come from environment variables (set in cam-rtsp.service).
"""
import os

import gi

gi.require_version("Gst", "1.0")
gi.require_version("GstRtspServer", "1.0")
from gi.repository import GLib, Gst, GstRtspServer  # noqa: E402

Gst.init(None)

BITRATE = int(os.environ.get("CAM_BITRATE", "4000000"))   # bits per second
FPS = int(os.environ.get("CAM_FPS", "25"))
GOP = int(os.environ.get("CAM_GOP", str(FPS)))            # one keyframe per second
WIDTH = int(os.environ.get("CAM_WIDTH", "1920"))
HEIGHT = int(os.environ.get("CAM_HEIGHT", "1080"))
BIND = os.environ.get("CAM_BIND", "10.42.0.152")
PORT = os.environ.get("CAM_PORT", "8554")

LAUNCH = (
    "( libcamerasrc"
    f" ! video/x-raw,width={WIDTH},height={HEIGHT},framerate={FPS}/1,format=NV12"
    " ! v4l2h264enc extra-controls=\"controls,"
    f"video_bitrate={BITRATE},h264_i_frame_period={GOP},repeat_sequence_header=1\""
    " ! video/x-h264,level=(string)4"
    " ! h264parse config-interval=-1"
    " ! rtph264pay name=pay0 pt=96 config-interval=-1 )"
)


def main():
    server = GstRtspServer.RTSPServer()
    server.set_address(BIND)
    server.set_service(PORT)
    factory = GstRtspServer.RTSPMediaFactory()
    factory.set_launch(LAUNCH)
    factory.set_shared(True)
    server.get_mount_points().add_factory("/cam", factory)
    if server.attach(None) == 0:
        raise SystemExit(f"cannot listen on {BIND}:{PORT}")
    print(f"serving rtsp://{BIND}:{PORT}/cam {WIDTH}x{HEIGHT} {FPS}fps "
          f"{BITRATE} bps gop={GOP}", flush=True)
    GLib.MainLoop().run()


if __name__ == "__main__":
    main()
