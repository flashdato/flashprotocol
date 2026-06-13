#!/usr/bin/env python3
import socket
import select
import queue
import threading
import time
import sys
import argparse
from protocol import (
    MsgType, decode, send_msg, recv_msg,
    UDP_PORT,
)


class Recipient:
    def __init__(self, nickname: str):
        self.nickname = nickname

    def listen_for_find(self) -> dict:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("", UDP_PORT))
        print(f"[LISTEN] Waiting as '{self.nickname}' on UDP port {UDP_PORT} ...\n")

        while True:
            raw, addr = sock.recvfrom(2048)

            try:
                msg = decode(raw.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                continue

            if msg["type"] != MsgType.FIND:
                continue
            if msg.get("to") != self.nickname:
                continue

            try:
                ttl  = int(msg.get("ttl", 0))
                port = int(msg.get("port", 0))
            except ValueError:
                continue

            if ttl <= 0:
                print(f"[LISTEN] Got request from {addr[0]} but TTL already expired. Ignoring.")
                continue

            sock.close()
            return {
                "ip":       addr[0],
                "port":     port,
                "uuid":     msg.get("uuid", ""),
                "deadline": time.time() + ttl,
            }

    def connect_tcp(self, info: dict) -> socket.socket:
        conn = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        conn.connect((info["ip"], info["port"]))
        print(f"[TCP]    Connected to {info['ip']}:{info['port']}")
        return conn

    def do_handshake(self, conn: socket.socket, sock_file, info: dict) -> bool:
        send_msg(conn, MsgType.HELLO, uuid=info["uuid"])
        print("[HANDSHAKE] Sent HELLO")

        if not select.select([conn], [], [], 10)[0]:
            print("[HANDSHAKE] No response within 10s")
            return False
        try:
            reply = recv_msg(sock_file)
        except (ConnectionError, ValueError, OSError) as e:
            print(f"[HANDSHAKE] Error — {e}")
            return False

        if reply["type"] == MsgType.WELCOME:
            print("[HANDSHAKE] Accepted\n")
            return True

        if reply["type"] == MsgType.NOPE:
            print(f"[HANDSHAKE] Rejected — {reply.get('reason', 'no reason given')}")
            return False

        print(f"[HANDSHAKE] Unexpected reply: {reply['type'].value}")
        return False

    def chat_loop(self, conn: socket.socket, sock_file):
        print("-" * 48)
        print("  Session open.  Waiting for messages.")
        print("  /quit  to close the connection.")
        print("-" * 48 + "\n")

        input_q = queue.Queue()

        def read_stdin():
            for line in sys.stdin:
                input_q.put(line.strip())

        t = threading.Thread(target=read_stdin, daemon=True)
        t.start()

        active = True
        while active:
            try:
                cmd = input_q.get_nowait()
                if cmd == "/quit":
                    send_msg(conn, MsgType.BYE, reason="user_quit")
                    if select.select([conn], [], [], 5)[0]:
                        try:
                            reply = recv_msg(sock_file)
                            if reply["type"] == MsgType.OK:
                                print("[BYE]    Peer confirmed close.")
                        except Exception:
                            pass
                    active = False
                    break
            except queue.Empty:
                pass

            if not select.select([conn], [], [], 0.3)[0]:
                continue
            try:
                msg = recv_msg(sock_file)
            except (ConnectionError, ValueError, OSError) as e:
                print(f"[!] {e}")
                break

            if msg["type"] == MsgType.MSG:
                print(f"peer > {msg.get('body', '')}")
                send_msg(conn, MsgType.ACK, seq=msg.get("seq", "0"))

            elif msg["type"] == MsgType.BYE:
                send_msg(conn, MsgType.OK)
                print("[BYE]    Initiator closed the session.")
                active = False

            else:
                print(f"[?] Unexpected message: {msg['type'].value}")

    def run(self):
        while True:
            info = self.listen_for_find()

            print(f"[INVITE] Request from {info['ip']}")
            print(f"         session: {info['uuid']}")
            ans = input("Accept? [Y/n]: ").strip().lower()
            if ans in ("n", "no"):
                print("Declined.\n")
                continue

            try:
                conn = self.connect_tcp(info)
            except (ConnectionRefusedError, OSError) as e:
                print(f"[TCP] Could not connect: {e}\n")
                continue

            sock_file = conn.makefile("r", encoding="utf-8")
            ok = self.do_handshake(conn, sock_file, info)

            if not ok:
                conn.close()
                continue

            try:
                self.chat_loop(conn, sock_file)
            finally:
                conn.close()
                print("[SESSION] Disconnected.\n")


def main():
    parser = argparse.ArgumentParser(description="FlashProtocol — Recipient")
    parser.add_argument("nickname", help="Your nickname on the network")
    args = parser.parse_args()
    Recipient(args.nickname).run()


if __name__ == "__main__":
    main()
