#!/usr/bin/env python3

from __future__ import annotations

import asyncio
import hashlib
import json
import signal
import threading
import time

from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any

from blake3 import blake3


# ============================================================
# CYTHAN DREAM-RX — AUTOMATED EXPERIMENTAL CHAIN
# ============================================================

NETWORK = "CYTHAN-DREAM-RX"
VERSION = "1.0.0"
CHAIN_ID = "CYTHAN-RX-01"
ALGORITHM = "CYTHAN-DREAM-RX-ALL"

DATA_DIR = Path("data/cythan_rx")
CHAIN_FILE = DATA_DIR / "chain.json"

CONTROL_HOST = "127.0.0.1"
CONTROL_PORT = 8444

BLOCK_INTERVAL = 60

PBKDF2_ROUNDS = 2048

SCRYPT_N = 1024
SCRYPT_R = 1
SCRYPT_P = 1
SCRYPT_DKLEN = 32

# Constant mining threshold.
THRESHOLD = int(
    "0000ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff",
    16,
)

RANDOMX_ENABLED = True

RANDOMX_KEY = (
    b"CYTHAN-DREAM-RX|"
    b"RANDOMX|V1"
)

_RANDOMX_VM = None
RUNNING = True


# ============================================================
# SERIALIZATION
# ============================================================

def canonical(value: Any) -> bytes:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


# ============================================================
# HASH FUNCTIONS
# ============================================================

def sha256(data: bytes) -> bytes:
    return hashlib.sha256(data).digest()


def sha256d(data: bytes) -> bytes:
    return sha256(sha256(data))


def blake3_256(data: bytes) -> bytes:
    return blake3(data).digest(length=32)


def scrypt256(data: bytes, salt: bytes) -> bytes:
    return hashlib.scrypt(
        password=data,
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=SCRYPT_DKLEN,
    )


def pbkdf2_512(data: bytes, salt: bytes) -> bytes:
    return hashlib.pbkdf2_hmac(
        "sha512",
        data,
        salt,
        PBKDF2_ROUNDS,
        64,
    )


# ============================================================
# JOATT
# ============================================================

def joatt(
    payload: bytes,
    previous: bytes = b"\x00" * 32,
) -> dict:

    b3_state = blake3_256(
        b"JOATT|BLAKE3|" +
        previous +
        payload
    )

    root = sha256d(
        b"JOATT|ROOT|" +
        previous +
        b3_state +
        payload
    )

    pbkdf = pbkdf2_512(
        root,
        b"JOATT|PBKDF2|" +
        CHAIN_ID.encode(),
    )

    stretched = scrypt256(
        pbkdf,
        b"JOATT|SCRYPT|" +
        CHAIN_ID.encode(),
    )

    mixed = blake3_256(
        b"JOATT|MIX|" +
        b3_state +
        root +
        pbkdf +
        stretched
    )

    checksum = blake3_256(
        b"JOATT|CHECKSUM|" +
        mixed
    )[:4]

    identifier64 = blake3_256(
        b"JOATT|ID64|" +
        checksum +
        mixed +
        previous
    )[:8]

    state256 = blake3_256(
        b"JOATT|STATE256|" +
        b3_state +
        root +
        pbkdf +
        stretched +
        mixed +
        checksum +
        identifier64
    )

    return {
        "blake3": b3_state.hex(),
        "root": root.hex(),
        "pbkdf2": pbkdf.hex(),
        "scrypt": stretched.hex(),
        "mix": mixed.hex(),
        "checksum": checksum.hex(),
        "identifier64": identifier64.hex(),
        "state256": state256.hex(),
    }


# ============================================================
# CYTHAN VECTOR
# ============================================================

def cythan_vector() -> bytes:
    return blake3_256(
        b"CYTHAN|VECTOR|" +
        NETWORK.encode() +
        b"|" +
        CHAIN_ID.encode()
    )


def vector_mix(state: bytes) -> bytes:
    return blake3_256(
        b"CYTHAN|VECTOR-MIX|" +
        cythan_vector() +
        state
    )


# ============================================================
# BTC/LTC-INSPIRED AUXILIARY MIX
# ============================================================

def btc_ltc_mix(state: bytes) -> dict:

    btc = sha256d(
        b"BTC|AUX|" +
        state
    )

    ltc = scrypt256(
        btc,
        b"LTC|AUX|" +
        state
    )

    merged = blake3_256(
        b"BTC|LTC|MERGE|" +
        btc +
        ltc
    )

    return {
        "btc": btc,
        "ltc": ltc,
        "merged": merged,
    }


# ============================================================
# EXPERIMENTAL X11-STYLE MIX
# ============================================================

def x11_experimental(state: bytes) -> bytes:

    stages = (
        b"BLAKE",
        b"BMW",
        b"GROESTL",
        b"SKEIN",
        b"JH",
        b"KECCAK",
        b"LUFFA",
        b"CUBEHASH",
        b"SHAVITE3",
        b"SIMD",
        b"ECHO",
    )

    current = state

    for index, stage in enumerate(stages):

        current = blake3_256(
            b"X11-EXPERIMENTAL|" +
            index.to_bytes(1, "big") +
            b"|" +
            stage +
            b"|" +
            current
        )

    return current


# ============================================================
# MINOTAUR
# ============================================================

def minotaur(state: bytes) -> bytes:

    left = blake3_256(
        b"MINOTAUR|LEFT|" +
        state
    )

    right = sha256d(
        b"MINOTAUR|RIGHT|" +
        state[::-1]
    )

    cross = bytes(
        a ^ b
        for a, b in zip(left, right)
    )

    return blake3_256(
        b"MINOTAUR|CROSS|" +
        left +
        cross +
        right
    )


# ============================================================
# OCTOPUS
# ============================================================

def octopus(state: bytes) -> bytes:

    branches = []

    for index in range(8):

        branches.append(
            blake3_256(
                b"OCTOPUS|" +
                index.to_bytes(1, "big") +
                state
            )
        )

    return blake3_256(
        b"OCTOPUS|FOLD|" +
        b"".join(branches)
    )


# ============================================================
# QUARK
# ============================================================

def quark(state: bytes) -> bytes:

    a = sha256d(
        b"QUARK|A|" +
        state
    )

    b = blake3_256(
        b"QUARK|B|" +
        a
    )

    c = scrypt256(
        b,
        b"QUARK|SCRYPT|" +
        state
    )

    return blake3_256(
        b"QUARK|FOLD|" +
        a +
        b +
        c
    )


# ============================================================
# ROTOR
# ============================================================

def rotate64(value: int, shift: int) -> int:

    shift &= 63

    if shift == 0:
        return value

    mask = 0xffffffffffffffff

    return (
        ((value << shift) & mask)
        |
        (value >> (64 - shift))
    )


def rotate_words(
    state: bytes,
    round_number: int,
) -> bytes:

    words = [
        int.from_bytes(
            state[index:index + 8],
            "big",
        )
        for index in range(
            0,
            len(state),
            8,
        )
    ]

    output = []

    for index, word in enumerate(words):

        shift = (
            round_number * 7 +
            index * 11
        ) & 63

        output.append(
            rotate64(
                word,
                shift,
            )
        )

    return b"".join(
        word.to_bytes(
            8,
            "big",
        )
        for word in output
    )


def entropy_rotor(
    state: bytes,
    rounds: int = 16,
) -> bytes:

    current = state

    for round_number in range(rounds):

        rotated = rotate_words(
            current,
            round_number,
        )

        current = blake3_256(
            b"ROTOR|" +
            round_number.to_bytes(2, "big") +
            rotated +
            current
        )

    return current


# ============================================================
# RANDOMX
# ============================================================

def randomx_vm():

    global _RANDOMX_VM

    if not RANDOMX_ENABLED:
        return None

    if _RANDOMX_VM is not None:
        return _RANDOMX_VM

    try:
        import randomx
    except ImportError as exc:
        raise RuntimeError(
            "RandomX is enabled but the Python "
            "RandomX binding is not installed.\n"
            "Install with: pip install randomx"
        ) from exc

    _RANDOMX_VM = randomx.RandomX(
        RANDOMX_KEY,
        full_mem=False,
        secure=True,
        large_pages=False,
    )

    return _RANDOMX_VM


def randomx_mix(state: bytes) -> bytes:

    vm = randomx_vm()

    if vm is None:
        return blake3_256(
            b"RANDOMX|DISABLED|" +
            state
        )

    result = vm(state)

    if not isinstance(result, bytes):
        result = bytes(result)

    if len(result) != 32:
        raise RuntimeError(
            "RandomX returned "
            f"{len(result)} bytes; expected 32"
        )

    return result


# ============================================================
# COMPLETE DREAM HASH
# ============================================================

def dream_hash(
    payload: bytes,
    previous: bytes = b"\x00" * 32,
) -> dict:

    j = joatt(
        payload,
        previous,
    )

    jstate = bytes.fromhex(
        j["state256"]
    )

    vector = vector_mix(
        jstate
    )

    btc_ltc = btc_ltc_mix(
        vector
    )

    x11 = x11_experimental(
        btc_ltc["merged"]
    )

    mino = minotaur(x11)

    octo = octopus(mino)

    quark_state = quark(octo)

    rotor = entropy_rotor(
        quark_state
    )

    rx = randomx_mix(
        rotor
    )

    final = blake3_256(
        b"CYTHAN-DREAM-RX|FINAL|" +
        jstate +
        vector +
        btc_ltc["merged"] +
        x11 +
        mino +
        octo +
        quark_state +
        rotor +
        rx
    )

    return {
        "joatt": j,
        "vector": vector.hex(),
        "btc": btc_ltc["btc"].hex(),
        "ltc": btc_ltc["ltc"].hex(),
        "btc_ltc": btc_ltc["merged"].hex(),
        "x11": x11.hex(),
        "minotaur": mino.hex(),
        "octopus": octo.hex(),
        "quark": quark_state.hex(),
        "rotor": rotor.hex(),
        "randomx": rx.hex(),
        "final": final.hex(),
    }


# ============================================================
# BLOCK
# ============================================================

@dataclass
class Block:

    height: int
    timestamp: int
    previous_hash: str
    nonce: int = 0
    hash: str = ""

    def header(self) -> dict:

        return {
            "algorithm": ALGORITHM,
            "version": VERSION,
            "network": NETWORK,
            "chain_id": CHAIN_ID,
            "height": self.height,
            "timestamp": self.timestamp,
            "previous_hash":
                self.previous_hash,
            "nonce": self.nonce,
        }

    def payload(self) -> bytes:

        return canonical(
            self.header()
        )

    def digest(self) -> bytes:

        result = dream_hash(
            self.payload()
        )

        return bytes.fromhex(
            result["final"]
        )


# ============================================================
# CONSTANT THRESHOLD
# ============================================================

def meets_threshold(
    digest: bytes,
) -> bool:

    return (
        int.from_bytes(
            digest,
            "big",
        )
        <= THRESHOLD
    )


# ============================================================
# BLOCKCHAIN
# ============================================================

class CythanChain:

    def __init__(self):

        DATA_DIR.mkdir(
            parents=True,
            exist_ok=True,
        )

        self.blocks: list[Block] = []

        if CHAIN_FILE.exists():
            self.load()
        else:
            self.create_genesis()

    @property
    def latest(self) -> Block:
        return self.blocks[-1]

    def create_genesis(self):

        block = Block(
            height=0,
            timestamp=0,
            previous_hash="00" * 32,
        )

        block.hash = (
            block.digest().hex()
        )

        self.blocks = [block]

        self.save()

        print(
            "[GENESIS]",
            block.hash,
        )

    def validate(self) -> bool:

        if not self.blocks:
            return False

        for index, block in enumerate(
            self.blocks
        ):

            if block.height != index:
                return False

            if index == 0:

                if block.previous_hash != (
                    "00" * 32
                ):
                    return False

                continue

            previous = (
                self.blocks[index - 1]
            )

            if block.previous_hash != (
                previous.hash
            ):
                return False

            digest = block.digest()

            if digest.hex() != block.hash:
                return False

            if not meets_threshold(
                digest
            ):
                return False

        return True

    def mine(self) -> bool:

        block = Block(
            height=len(self.blocks),
            timestamp=int(time.time()),
            previous_hash=self.latest.hash,
        )

        started = time.monotonic()

        while RUNNING:

            digest = block.digest()

            if meets_threshold(digest):

                block.hash = digest.hex()

                self.blocks.append(block)

                self.save()

                elapsed = (
                    time.monotonic()
                    - started
                )

                print()
                print("=" * 64)
                print(
                    "[BLOCK]",
                    block.height,
                )
                print(
                    "[NONCE]",
                    block.nonce,
                )
                print(
                    "[HASH]",
                    block.hash,
                )
                print(
                    "[TIME]",
                    f"{elapsed:.3f}s",
                )
                print("=" * 64)

                return True

            block.nonce += 1

        return False

    def save(self):

        temporary = (
            CHAIN_FILE.with_suffix(
                ".tmp"
            )
        )

        data = {
            "algorithm": ALGORITHM,
            "version": VERSION,
            "network": NETWORK,
            "chain_id": CHAIN_ID,
            "threshold":
                f"{THRESHOLD:064x}",
            "randomx":
                RANDOMX_ENABLED,
            "blocks": [
                asdict(block)
                for block in self.blocks
            ],
        }

        temporary.write_text(
            json.dumps(
                data,
                indent=2,
            ),
            encoding="utf-8",
        )

        temporary.replace(
            CHAIN_FILE
        )

    def load(self):

        data = json.loads(
            CHAIN_FILE.read_text(
                encoding="utf-8"
            )
        )

        if data.get(
            "chain_id"
        ) != CHAIN_ID:

            raise RuntimeError(
                "chain ID mismatch"
            )

        self.blocks = [
            Block(**block)
            for block in data["blocks"]
        ]

        if not self.validate():
            raise RuntimeError(
                "stored chain validation failed"
            )


# ============================================================
# LOCAL CONTROL
# ============================================================

async def send_json(
    writer,
    value: dict,
):

    writer.write(
        (
            json.dumps(
                value,
                separators=(",", ":"),
            ) + "\n"
        ).encode()
    )

    await writer.drain()


async def handle_control(
    reader,
    writer,
    chain: CythanChain,
):

    try:

        while RUNNING:

            line = await reader.readline()

            if not line:
                break

            try:
                request = json.loads(
                    line.decode()
                )
            except Exception:

                await send_json(
                    writer,
                    {
                        "ok": False,
                        "error": "invalid JSON",
                    },
                )

                continue

            command = str(
                request.get(
                    "command",
                    "",
                )
            ).upper()

            if command == "PING":

                await send_json(
                    writer,
                    {
                        "ok": True,
                        "response": "PONG",
                    },
                )

            elif command == "STATUS":

                await send_json(
                    writer,
                    {
                        "ok": True,
                        "algorithm":
                            ALGORITHM,
                        "network":
                            NETWORK,
                        "height":
                            len(chain.blocks) - 1,
                        "threshold":
                            f"{THRESHOLD:064x}",
                        "randomx":
                            RANDOMX_ENABLED,
                    },
                )

            elif command == "VALIDATE":

                await send_json(
                    writer,
                    {
                        "ok":
                            chain.validate(),
                    },
                )

            elif command == "GET_BLOCK":

                height = request.get(
                    "height"
                )

                if (
                    not isinstance(
                        height,
                        int,
                    )
                    or not (
                        0 <= height <
                        len(chain.blocks)
                    )
                ):

                    await send_json(
                        writer,
                        {
                            "ok": False,
                            "error":
                                "block not found",
                        },
                    )

                    continue

                await send_json(
                    writer,
                    {
                        "ok": True,
                        "block":
                            asdict(
                                chain.blocks[
                                    height
                                ]
                            ),
                    },
                )

            elif command == "GET_CHAIN":

                await send_json(
                    writer,
                    {
                        "ok": True,
                        "height":
                            len(chain.blocks) - 1,
                        "blocks": [
                            asdict(block)
                            for block in chain.blocks
                        ],
                    },
                )

            elif command == "STOP":

                await send_json(
                    writer,
                    {
                        "ok": True,
                        "response":
                            "SHUTDOWN",
                    },
                )

                shutdown()
                break

            else:

                await send_json(
                    writer,
                    {
                        "ok": False,
                        "error":
                            "unknown command",
                    },
                )

    except (
        ConnectionResetError,
        BrokenPipeError,
        asyncio.IncompleteReadError,
    ):
        pass

    finally:

        writer.close()

        try:
            await writer.wait_closed()
        except Exception:
            pass


async def control_server(
    chain: CythanChain,
):

    server = await asyncio.start_server(
        lambda reader, writer:
            handle_control(
                reader,
                writer,
                chain,
            ),
        CONTROL_HOST,
        CONTROL_PORT,
    )

    print(
        f"[CONTROL] "
        f"{CONTROL_HOST}:{CONTROL_PORT}"
    )

    async with server:

        while RUNNING:
            await asyncio.sleep(0.5)


def start_control_server(
    chain: CythanChain,
):

    try:
        asyncio.run(
            control_server(chain)
        )
    except OSError as error:
        print(
            "[CONTROL ERROR]",
            error,
        )


# ============================================================
# SHUTDOWN
# ============================================================

def shutdown(
    signum=None,
    frame=None,
):

    global RUNNING

    if RUNNING:
        print("\n[SHUTDOWN]")

    RUNNING = False


signal.signal(
    signal.SIGINT,
    shutdown,
)

signal.signal(
    signal.SIGTERM,
    shutdown,
)


# ============================================================
# AUTOMATION
# ============================================================

def automate():

    chain = CythanChain()

    network_thread = threading.Thread(
        target=start_control_server,
        args=(chain,),
        daemon=True,
        name="cythan-control",
    )

    network_thread.start()

    print()
    print("=" * 72)
    print("                 CYTHAN DREAM-RX")
    print("=" * 72)
    print("Algorithm :", ALGORITHM)
    print("Network   :", NETWORK)
    print("Chain ID  :", CHAIN_ID)
    print(
        "RandomX   :",
        "ENABLED"
        if RANDOMX_ENABLED
        else "DISABLED",
    )
    print(
        "Threshold :",
        f"{THRESHOLD:064x}",
    )
    print()
    print("Pipeline:")
    print("  JOATT")
    print("    -> CYTHAN VECTOR")
    print("    -> BTC/LTC AUX MIX")
    print("    -> X11-STYLE MIX")
    print("    -> MINOTAUR")
    print("    -> OCTOPUS x8")
    print("    -> QUARK")
    print("    -> ROTOR x16")
    print("    -> RANDOMX")
    print("    -> BLAKE3 FINAL")
    print("    -> CONSTANT THRESHOLD")
    print("=" * 72)

    while RUNNING:

        try:

            if not chain.validate():
                raise RuntimeError(
                    "CHAIN VALIDATION FAILED"
                )

            print(
                f"\n[MINING] "
                f"height={len(chain.blocks)}"
            )

            started = time.monotonic()

            if not chain.mine():
                break

            elapsed = (
                time.monotonic()
                - started
            )

            remaining = (
                BLOCK_INTERVAL -
                elapsed
            )

            if remaining > 0:

                print(
                    "[WAIT]",
                    f"{remaining:.3f}s",
                )

                deadline = (
                    time.monotonic()
                    + remaining
                )

                while (
                    RUNNING and
                    time.monotonic() <
                    deadline
                ):

                    time.sleep(
                        min(
                            1.0,
                            max(
                                0.01,
                                deadline -
                                time.monotonic(),
                            ),
                        )
                    )

        except KeyboardInterrupt:

            shutdown()
            break

        except Exception as error:

            print(
                "[ERROR]",
                repr(error),
            )

            time.sleep(2)

    try:
        chain.save()
    except Exception as error:
        print(
            "[SAVE ERROR]",
            repr(error),
        )

    print()
    print("=" * 72)
    print("             CYTHAN DREAM-RX STOPPED")
    print("=" * 72)
    print(
        "Final height:",
        len(chain.blocks) - 1,
    )


# ============================================================
# ENTRY
# ============================================================

if __name__ == "__main__":
    automate()