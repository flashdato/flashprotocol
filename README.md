# FlashProtocol

A custom application-layer chat protocol for local area networks. Two applications — an Initiator and a Recipient — find each other using UDP broadcast and then exchange messages over a verified TCP session.

No third-party libraries. No configuration files. Just Python and sockets.

---

## How it works

1. The Initiator broadcasts a discovery packet on the LAN containing the target nickname, a session UUID, a TTL, and a TCP port
2. Any machine running the Recipient app with a matching nickname sees the broadcast and prompts the user to accept
3. If accepted, the Recipient opens a TCP connection back to the Initiator and they complete a UUID-based handshake
4. The Initiator sends messages; the Recipient acknowledges each one before the next is sent (simplex, stop-and-wait)
5. Either side can close the session cleanly with a BYE/OK exchange

---

## Requirements

- Python 3.10 or newer
- Both machines on the same local network (or two terminals on the same machine)
- Port 54321 (UDP) open for discovery
- Port 55100 (TCP, or whichever `--port` you pick) open for the session

---

## Running it

**Terminal 1 — start the Recipient first:**
```
python src/recipient.py alice
```

**Terminal 2 — start the Initiator:**
```
python src/initiator.py alice
```

The Recipient will print an incoming request and ask `Accept? [Y/n]:`. After you type Y, the handshake completes and the Initiator can start sending messages.

**Optional arguments for the Initiator:**
```
python src/initiator.py alice --ttl 60 --port 55200
```

| Argument | Default | Description |
|----------|---------|-------------|
| `recipient` | (required) | Nickname of the person to reach |
| `--ttl` | 30 | Seconds to wait for a reply before giving up |
| `--port` | 55100 | TCP port to listen on |

---

## Wire format

Every message is a single UTF-8 line:

```
TYPE|version=FP/1|field=value|...|body=text content
```

The `body` field is always last and can contain any character except newline.

**Example exchange:**
```
FIND|version=FP/1|to=alice|uuid=a3f2c1d0-...|ttl=30|port=55100
HELLO|version=FP/1|uuid=a3f2c1d0-...
WELCOME|version=FP/1|uuid=a3f2c1d0-...
MSG|version=FP/1|seq=1|body=hey are you there?
ACK|version=FP/1|seq=1
BYE|version=FP/1|reason=user_quit
OK|version=FP/1
```

---

## Message types

| Type | Transport | Sent by | Purpose |
|------|-----------|---------|---------|
| FIND | UDP broadcast | Initiator | Discover recipient by nickname |
| HELLO | TCP | Recipient | Start handshake, echo UUID |
| WELCOME | TCP | Initiator | Accept the handshake |
| NOPE | TCP | Initiator | Reject (wrong UUID, expired TTL, bad message) |
| MSG | TCP | Initiator | Send a text message |
| ACK | TCP | Recipient | Confirm message received |
| BYE | TCP | either | Request session close |
| OK | TCP | either | Confirm session close |

---

## Session flow

```
Initiator                                      Recipient
    |                                              |
    |  -- FIND (UDP broadcast) --------------->    |
    |                                              |  [user prompted Y/n]
    |  <-- TCP connect -------------------------   |
    |                                              |
    |  <-- HELLO|uuid=... -------------------      |
    |  -- WELCOME|uuid=... ----------------->      |
    |                                              |
    |  -- MSG|seq=1|body=hello ------------->      |
    |  <-- ACK|seq=1 -----------------------       |
    |                                              |
    |  -- BYE|reason=user_quit ------------>       |
    |  <-- OK ------------------------------       |
    |                                              |
 [closed]                                      [closed]
```

---

## File structure

```
flashprotocol/
├── src/
│   ├── protocol.py      shared encode/decode and send/recv functions
│   ├── initiator.py     discovery, handshake, and chat sender
│   └── recipient.py     listener, handshake, and chat receiver
└── docs/
    └── protocol_spec.md full protocol specification document
```

---

## Testing on one machine

Open two terminals in the same directory:

```
# terminal 1
python src/recipient.py testuser

# terminal 2
python src/initiator.py testuser
```

The UDP broadcast will loop back and the recipient will pick it up. Both windows need to be running before the Initiator's TTL expires.

---

## Protocol specification

The full protocol document is in [docs/protocol_spec.md](docs/protocol_spec.md). It covers message format rules, all eight message types with field tables, state machines for both sides, a full sequence diagram, and error handling.
