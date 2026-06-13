# FlashProtocol Specification

**Version:** FP/1  
**Revision:** 1.0  

---

## 1. Overview

FlashProtocol (FP/1) is an application-layer protocol designed for real-time text messaging between two peers on a local area network (LAN). It operates over UDP for peer discovery and TCP for reliable session management and message exchange.

The protocol follows four sequential phases: discovery, connection, handshaking, and message exchange. Communication is simplex — the Initiator sends text messages and the Recipient sends acknowledgments. Either side may close the session at any time using a graceful two-message close sequence.

---

## 2. Design Goals

- **Discoverability** — peers can find each other without preconfigured IP addresses, using UDP broadcast
- **Session integrity** — a UUID generated per session prevents message cross-contamination between concurrent or successive requests
- **Clock independence** — the deadline is transmitted as a duration (TTL in seconds), not an absolute timestamp, so clock differences between machines do not affect correctness
- **Readability** — the wire format is plain text, making it easy to debug with standard tools like `nc` or Wireshark
- **Simplicity** — no external libraries required; the full protocol is implemented using standard TCP/IP socket primitives

---

## 3. Transport Model

FlashProtocol uses two IP transport protocols:

| Phase | Transport | Port | Direction |
|-------|-----------|------|-----------|
| Discovery | UDP | 54321 | Initiator broadcasts to 255.255.255.255 |
| Session | TCP | configurable (default 55100) | Recipient connects to Initiator |

The Initiator starts by sending a UDP broadcast. Any node listening on port 54321 that matches the intended nickname may respond by opening an outbound TCP connection to the IP address and port number embedded in the broadcast.

This asymmetry — where the Recipient opens the TCP connection back to the Initiator — means the Initiator needs no prior knowledge of the Recipient's address.

---

## 4. Message Format

Every FlashProtocol message is a single UTF-8 encoded line, terminated by a newline character (`\n`):

```
TYPE|version=FP/1|field=value|field=value|body=message text
```

### 4.1 Encoding rules

- The pipe character (`|`) separates the message type from fields and separates fields from each other
- Each field follows the pattern `key=value`
- The `version` field must appear immediately after the message type
- The `body` field, when present, must be the **last** field in the message
- The `body` field may contain any character except `\n` (including spaces and `|` characters, since it is always parsed last)
- All other field values must not contain `|` or `\n`
- Encoding is UTF-8 for all messages, on both UDP and TCP

### 4.2 Field reference

| Field | Type | Description |
|-------|------|-------------|
| `version` | string | Protocol version, always `FP/1` |
| `to` | string | Recipient nickname (FIND only) |
| `uuid` | string | UUID v4 identifying the session |
| `ttl` | integer | Time-to-live in seconds from the moment of sending |
| `port` | integer | TCP port the Initiator is listening on |
| `reason` | string | Human-readable reason for NOPE or BYE |
| `seq` | integer | Message sequence number, starting at 1 |
| `body` | string | Text content of a MSG |

---

## 5. Message Types

### 5.1 FIND

Sent by the Initiator via UDP broadcast to discover the Recipient.

```
FIND|version=FP/1|to=<nickname>|uuid=<uuid>|ttl=<seconds>|port=<tcp_port>
```

**Example:**
```
FIND|version=FP/1|to=alice|uuid=a3f2c1d0-...|ttl=30|port=55100
```

| Field | Required | Description |
|-------|----------|-------------|
| `to` | yes | Nickname being sought |
| `uuid` | yes | Unique session identifier (UUID v4) |
| `ttl` | yes | Seconds until the request expires |
| `port` | yes | TCP port the Initiator is listening on |

When the Recipient receives FIND, it computes its own deadline as `current_time + ttl`. This avoids any dependency on clock synchronization between machines.

---

### 5.2 HELLO

Sent by the Recipient over TCP to begin handshaking.

```
HELLO|version=FP/1|uuid=<uuid>
```

**Example:**
```
HELLO|version=FP/1|uuid=a3f2c1d0-...
```

| Field | Required | Description |
|-------|----------|-------------|
| `uuid` | yes | Must match the UUID from the FIND message |

---

### 5.3 WELCOME

Sent by the Initiator to accept the handshake.

```
WELCOME|version=FP/1|uuid=<uuid>
```

**Example:**
```
WELCOME|version=FP/1|uuid=a3f2c1d0-...
```

After receiving WELCOME, the Recipient enters the listening phase.

---

### 5.4 NOPE

Sent by the Initiator to reject the handshake.

```
NOPE|version=FP/1|reason=<reason>
```

**Example:**
```
NOPE|version=FP/1|reason=uuid_mismatch
```

| Reason value | Meaning |
|---|---|
| `expected_HELLO` | First TCP message was not HELLO |
| `uuid_mismatch` | UUID does not match any active session |
| `deadline_expired` | The session TTL has already passed |
| `bad_message` | Message was malformed or unrecognized |

---

### 5.5 MSG

Sent by the Initiator with a text message. The Recipient must reply with ACK before the Initiator sends the next message.

```
MSG|version=FP/1|seq=<n>|body=<text>
```

**Example:**
```
MSG|version=FP/1|seq=1|body=hello, are you there?
```

| Field | Required | Description |
|-------|----------|-------------|
| `seq` | yes | Sequence number starting at 1, incremented per message |
| `body` | yes | The text content — may contain any character except `\n` |

---

### 5.6 ACK

Sent by the Recipient to confirm receipt of a MSG.

```
ACK|version=FP/1|seq=<n>
```

**Example:**
```
ACK|version=FP/1|seq=1
```

| Field | Required | Description |
|-------|----------|-------------|
| `seq` | yes | Sequence number of the MSG being acknowledged |

---

### 5.7 BYE

Sent by either party to initiate session closure.

```
BYE|version=FP/1|reason=<reason>
```

**Example:**
```
BYE|version=FP/1|reason=user_quit
```

| Reason value | Meaning |
|---|---|
| `user_quit` | User typed `/quit` |

The sender of BYE must wait for an OK reply before closing the TCP connection.

---

### 5.8 OK

Sent in response to BYE to confirm session closure.

```
OK|version=FP/1
```

After sending or receiving OK, both sides close the TCP connection.

---

## 6. Session Lifecycle

### 6.1 Initiator state machine

```
[IDLE]
   |
   |  broadcast FIND on UDP
   v
[DISCOVERING]
   |
   |  TCP connection received from Recipient
   v
[HANDSHAKING]
   |  receive HELLO
   |  verify UUID matches and TTL not expired
   |  send WELCOME
   v
[CHATTING]
   |  send MSG -> wait for ACK -> repeat
   |
   |  user types /quit  ->  send BYE -> wait OK
   v
[CLOSED]
```

Additional transitions from CHATTING:
- Receive BYE from peer -> send OK -> CLOSED
- TCP connection lost -> CLOSED

Additional transitions from HANDSHAKING:
- UUID mismatch -> send NOPE -> CLOSED
- TTL expired -> send NOPE -> CLOSED
- Malformed message -> send NOPE -> CLOSED

---

### 6.2 Recipient state machine

```
[IDLE]
   |
   |  receive FIND on UDP, nickname matches, TTL > 0
   |  user accepts
   v
[CONNECTING]
   |
   |  open TCP connection to Initiator
   v
[HANDSHAKING]
   |  send HELLO with UUID
   |  wait for WELCOME or NOPE
   v
[LISTENING]
   |  receive MSG -> print -> send ACK -> repeat
   |
   |  user types /quit -> send BYE -> wait OK
   v
[CLOSED]
```

Additional transitions from HANDSHAKING:
- Receive NOPE -> CLOSED, restart outer loop
- Timeout -> CLOSED, restart outer loop

Additional transitions from LISTENING:
- Receive BYE from peer -> send OK -> CLOSED

---

### 6.3 Full message sequence

```
Initiator                                          Recipient
    |                                                  |
    |  -- FIND (UDP broadcast) ------------------->    |
    |                                                  |  user prompted Y/n
    |  <-- TCP connect (Recipient initiates) -------   |
    |                                                  |
    |  <-- HELLO|uuid=a3f2... -------------------      |
    |  -- WELCOME|uuid=a3f2... ----------------->      |
    |                                                  |
    |  -- MSG|seq=1|body=hey are you there? ----->     |
    |  <-- ACK|seq=1 ----------------------------      |
    |                                                  |
    |  -- MSG|seq=2|body=everything ok? -------->      |
    |  <-- ACK|seq=2 ----------------------------      |
    |                                                  |
    |  -- BYE|reason=user_quit ----------------->      |
    |  <-- OK -----------------------------------       |
    |                                                  |
   [closed]                                         [closed]
```

---

## 7. Error Handling

| Condition | Where detected | Response |
|-----------|----------------|----------|
| Malformed or unknown message | `decode()` raises ValueError | During UDP: ignore. During handshake: send NOPE. During session: print warning |
| Wrong version field | `decode()` raises ValueError | Same as malformed message |
| UUID mismatch on HELLO | Initiator handshake | Send NOPE with `uuid_mismatch`, close |
| TTL expired at handshake time | Initiator checks `time.time()` | Send NOPE with `deadline_expired`, close |
| No TCP connection within TTL | `select()` returns empty | Print error, exit |
| 30s wait for ACK exceeded | `socket.timeout` in chat loop | Print warning, continue waiting for next input |
| Peer disconnects during session | `ConnectionError` from `recv_msg()` | Print error, end session |
| Recipient TCP connect fails | `OSError` | Print error, restart discovery loop |

---

## 8. Assumptions and Limitations

- Both peers must be on the same LAN subnet for the UDP broadcast (255.255.255.255) to be delivered. Routers typically do not forward broadcast packets.
- The `body` field of a MSG may contain `|` characters, but not `\n`. This is a deliberate protocol constraint documented in Section 4.1.
- Only one active session is supported per process at a time.
- The protocol does not provide encryption, authentication, or integrity verification of message contents.
- The Recipient's stdin is polled in 300ms intervals, which means `/quit` may take up to 300ms to register.
- Port 54321 (UDP) and the configured TCP port must not be blocked by the local firewall on either machine.
