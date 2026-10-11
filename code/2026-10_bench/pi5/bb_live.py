#!/usr/bin/env python3
"""Pi 5 buffer board - live relay for the internal network (bench v1).

The VMS / server pulls live video from the board exactly as it would from a camera:
    rtsp://<board>:8554/live
The board relays the camera's H.264 without re-encoding. It connects to the camera
only while at least one viewer is connected (shared media). Recording does not
depend on this process: bb-recorder has its own camera connection.
Port 8554 is firewalled to the server's address (bb_live.nft) because this live
copy is plaintext, like any camera's RTSP stream.
"""
import os

import gi

gi.require_version("Gst", "1.0")
gi.require_version("GstRtspServer", "1.0")
from gi.repository import GLib, Gst, GstRtspServer  # noqa: E402

Gst.init(None)

CAM = os.environ.get("BB_CAMERA_URL", "rtsp://10.42.0.152:8554/cam")
BIND = os.environ.get("BB_LIVE_BIND", "0.0.0.0")
PORT = os.environ.get("BB_LIVE_PORT", "8554")

LAUNCH = (
    f"( rtspsrc location={CAM} latency=200 protocols=tcp"
    " ! rtph264depay ! h264parse config-interval=-1"
    " ! rtph264pay name=pay0 pt=96 config-interval=-1 )"
)


def main():
    server = GstRtspServer.RTSPServer()
    server.set_address(BIND)
    server.set_service(PORT)
    factory = GstRtspServer.RTSPMediaFactory()
    factory.set_launch(LAUNCH)
    factory.set_shared(True)
    server.get_mount_points().add_factory("/live", factory)
    if server.attach(None) == 0:
        raise SystemExit(f"cannot listen on {BIND}:{PORT}")
    print(f"relaying {CAM} as rtsp://{BIND}:{PORT}/live", flush=True)
    GLib.MainLoop().run()


if __name__ == "__main__":
    main()
