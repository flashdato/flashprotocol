#!/usr/bin/env python3
import socket
import select
import uuid
import time
import argparse
from protocol import (
    MsgType, encode, send_msg, recv_msg,
    UDP_PORT, DEFAULT_TCP_PORT, DEFAULT_TTL,
)


class Initiator:
    def __init__(self, recipient: str, ttl: int, port: int):
        self.recipient  = recipient
        self.ttl        = ttl
        self.port       = port
        self.session_id = str(uuid.uuid4())
        self.deadline   = time.time() + ttl
        self._seq       = 0

    def broadcast_find(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.sendto(
            encode(MsgType.FIND,
                   to=self.recipient,
                   uuid=self.session_id,
                   ttl=self.ttl,
                   port=self.port),
            ("<broadcast>", UDP_PORT),
        )
        sock.close()
        print(f"[FIND]  Looking for '{self.recipient}' on the network ...")
        print(f"        session={self.session_id}")
        print(f"        ttl={self.ttl}s  port={self.port}\n")

    def wait_for_tcp(self) -> socket.socket:
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("", self.port))
        srv.listen(1)

        remaining = self.deadline - time.time()
        if remaining <= 0:
            srv.close()
            raise TimeoutError("TTL already expired before anyone could connect")

        print(f"[TCP]   Listening for incoming connection ({remaining:.0f}s left) ...")
        ready, _, _ = select.select([srv], [], [], remaining)
        if not ready:
            srv.close()
            raise TimeoutError(f"No response from '{self.recipient}' within {self.ttl}s")

        conn, addr = srv.accept()
        srv.close()
        print(f"[TCP]   Connection from {addr[0]}")
        return conn

    def do_handshake(self, conn: socket.socket, sock_file) -> bool:
        ready, _, _ = select.select([conn], [], [], 10)
        if not ready:
            print("[HANDSHAKE] Timed out waiting for HELLO")
            return False
        try:
            msg = recv_msg(sock_file)
        except (ValueError, ConnectionError, OSError) as e:
            send_msg(conn, MsgType.NOPE, reason="bad_message")
            print(f"[HANDSHAKE] Bad message — {e}")
            return False

        if msg["type"] != MsgType.HELLO:
            send_msg(conn, MsgType.NOPE, reason="expected_HELLO")
            print(f"[HANDSHAKE] Expected HELLO, got {msg['type'].value}")
            return False

        if msg.get("uuid") != self.session_id:
            send_msg(conn, MsgType.NOPE, reason="uuid_mismatch")
            print("[HANDSHAKE] UUID does not match — rejected")
            return False

        if time.time() > self.deadline:
            send_msg(conn, MsgType.NOPE, reason="deadline_expired")
            print("[HANDSHAKE] TTL expired — rejected")
            return False

        send_msg(conn, MsgType.WELCOME, uuid=self.session_id)
        print("[HANDSHAKE] Accepted\n")
        return True

    def chat_loop(self, conn: socket.socket, sock_file):
        print("-" * 48)
        print("  Session open.  Type a message, then Enter.")
        print("  /quit  to close the connection.")
        print("-" * 48 + "\n")

        while True:
            try:
                text = input("you > ").strip()
            except (EOFError, KeyboardInterrupt):
                text = "/quit"

            if text == "/quit":
                send_msg(conn, MsgType.BYE, reason="user_quit")
                if select.select([conn], [], [], 5)[0]:
                    try:
                        reply = recv_msg(sock_file)
                        if reply["type"] == MsgType.OK:
                            print("[BYE]   Peer confirmed close.")
                    except Exception:
                        pass
                break

            if not text:
                continue

            self._seq += 1
            send_msg(conn, MsgType.MSG, seq=self._seq, body=text)

            if not select.select([conn], [], [], 30)[0]:
                print("  [!] No reply in 30s — peer may have disconnected")
                continue
            try:
                reply = recv_msg(sock_file)
            except (ConnectionError, OSError):
                print("  [!] Connection lost")
                break

            if reply["type"] == MsgType.ACK:
                pass
            elif reply["type"] == MsgType.BYE:
                send_msg(conn, MsgType.OK)
                print("[BYE]   Peer closed the session.")
                break
            else:
                print(f"  [?] Unexpected reply: {reply['type'].value}")

    def run(self):
        self.broadcast_find()

        try:
            conn = self.wait_for_tcp()
        except TimeoutError as e:
            print(f"[ERROR] {e}")
            return

        sock_file = conn.makefile("r", encoding="utf-8")
        ok = self.do_handshake(conn, sock_file)

        if not ok:
            print("[ERROR] Handshake failed. Closing.")
            conn.close()
            return

        try:
            self.chat_loop(conn, sock_file)
        finally:
            conn.close()
            print("[SESSION] Disconnected.")


def main():
    parser = argparse.ArgumentParser(description="FlashProtocol — Initiator")
    parser.add_argument("recipient",
                        help="Nickname of the person you want to reach")
    parser.add_argument("--ttl", type=int, default=DEFAULT_TTL,
                        help=f"Seconds to wait for a reply (default: {DEFAULT_TTL})")
    parser.add_argument("--port", type=int, default=DEFAULT_TCP_PORT,
                        help=f"TCP port to listen on (default: {DEFAULT_TCP_PORT})")
    args = parser.parse_args()
    Initiator(args.recipient, args.ttl, args.port).run()


if __name__ == "__main__":
    main()
