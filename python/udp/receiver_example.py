from __future__ import annotations

import argparse
import datetime as dt
import select
import socket
import time

from udp_pose import UDP_POSE_PORT, parse_pose_packet, parse_timing_packet


def main() -> None:
    parser = argparse.ArgumentParser(description="Receive EM beacon UDP pose and Type 3 telemetry packets.")
    parser.add_argument("--bind-ip", default="0.0.0.0", help="Local bind IP")
    parser.add_argument("--port", type=int, default=UDP_POSE_PORT, help="UDP port")
    parser.add_argument("--max-packets", type=int, default=0, help="Stop after N pose packets (0 = infinite)")
    parser.add_argument("--max-seconds", type=float, default=0.0, help="Stop after this many seconds (0 = infinite)")
    args = parser.parse_args()

    deadline = time.monotonic() + args.max_seconds if args.max_seconds > 0 else None
    packet_count = 0
    timing_count = 0
    invalid_packets = 0
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.bind((args.bind_ip, args.port))
            sock.setblocking(False)
            print(f"Listening on {args.bind_ip}:{args.port}", flush=True)
            while True:
                # Bound the wait even when idle so Windows can dispatch Ctrl+C.
                wait = 0.2
                if deadline is not None:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        break
                    wait = min(wait, remaining)
                if not select.select([sock], [], [], wait)[0]:
                    continue
                try:
                    data, addr = sock.recvfrom(2048)
                except BlockingIOError:
                    continue
                try:
                    if len(data) >= 4 and data[:3] == b"EM\x01" and data[3] == 3:
                        timing = parse_timing_packet(data)
                        timing_count += 1
                        print(f"Type3 seq={timing.header.seq} items={len(timing.items)} from {addr[0]}:{addr[1]}")
                        for item in timing.items:
                            battery = "--" if item.battery_percent_or_none is None else f"{item.battery_percent_or_none}%"
                            stationary = {None: "unknown", False: "not_confirmed", True: "stationary"}[item.stationary]
                            print(
                                f"  sensor={item.sensor_id:>3} battery={battery:<4} "
                                f"battery_valid={int(item.battery_valid)} "
                                f"quality={item.field_quality_name:<7} "
                                f"quality_valid={int(item.field_quality_valid)} "
                                f"stationary={stationary} stationary_valid={int(item.stationary_valid)}"
                            )
                        continue
                    header, items = parse_pose_packet(data)
                except ValueError as exc:
                    invalid_packets += 1
                    if invalid_packets == 1 or invalid_packets % 100 == 0:
                        print(f"Ignored non-pose/invalid packets={invalid_packets}: {exc}")
                    continue
                ts = dt.datetime.fromtimestamp(header.timestamp_ns / 1e9, dt.timezone.utc)
                print(f"\nPose seq={header.seq} poses={header.pose_count} frame_id={header.frame_id} time={ts.isoformat()} from {addr[0]}:{addr[1]}")
                for item in items:
                    pos = item.position
                    quat = item.quaternion
                    print(
                        f"  sensor={item.sensor_id:>3} state=0x{item.tracking_state:02X} "
                        f"pos=({pos[0]:+.4f}, {pos[1]:+.4f}, {pos[2]:+.4f}) "
                        f"quat=({quat[0]:+.4f}, {quat[1]:+.4f}, {quat[2]:+.4f}, {quat[3]:+.4f})"
                    )
                packet_count += 1
                if args.max_packets > 0 and packet_count >= args.max_packets:
                    break
    except KeyboardInterrupt:
        pass
    print(f"Stopped: pose_packets={packet_count} timing_packets={timing_count} invalid_packets={invalid_packets}")


if __name__ == "__main__":
    main()
