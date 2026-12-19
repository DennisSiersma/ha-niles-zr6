"""Low-level RS-232-over-IP protocol client for the Niles ZR-6 MultiZone Receiver.

Protocol reference: "ZR-6 MultiZone Receiver RS-232C Control Protocols" (Niles Audio).

Important design note: many RS232-over-IP bridges accept only ONE TCP client at
a time. To allow other controllers (e.g. Node-RED) to share the bridge, this
client deliberately uses a connect -> send -> read -> disconnect pattern for
every operation instead of holding a persistent socket. All operations are
serialized with an asyncio lock.

This module has no Home Assistant dependencies so it can be unit-tested
standalone.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass

_LOGGER = logging.getLogger(__name__)

CONNECT_TIMEOUT = 5.0
READ_TIMEOUT = 3.0
# The protocol document specifies commands terminated with a carriage return.
TERMINATOR = b"\r"

# Zone specific command (zsc) codes from the official protocol document.
CMD_SOURCE = {1: "01", 2: "02", 3: "03", 4: "04", 5: "05", 6: "06"}
CMD_OFF = "10"
CMD_MUTE = "11"  # toggle
CMD_VOL_UP = "12"
CMD_VOL_DOWN = "13"
# Bass/treble step codes: the protocol document lists these in its hex-code
# table (80/81/82/83); zsc command codes are sent as decimal strings.
CMD_BASS_UP = "128"
CMD_BASS_DOWN = "129"
CMD_TREBLE_UP = "130"
CMD_TREBLE_DOWN = "131"

TONE_MIN = -7
TONE_MAX = 7

# Safety caps for closed-loop stepping.
MAX_VOLUME_STEPS = 110
MAX_VOLUME_ROUNDS = 4
MAX_TONE_STEPS = 16

# After a zone select (znc,4) the ZR-6 needs a moment before its status reply
# (znc,5) describes the new zone: a reply sent too soon carries the new zone
# number with the previous zone's data. Measured on real hardware, where a
# query 100 ms after the select regularly returned the previous zone's data.
ZONE_SETTLE = 0.3


@dataclass
class ZoneStatus:
    """Parsed status of one zone (from a 'usc,2,...' response)."""

    zone: int
    source: int  # 1-6
    power: bool
    volume: int  # 0-100
    muted: bool
    bass: int  # -7..+7
    treble: int  # -7..+7


def parse_usc(line: str) -> ZoneStatus | None:
    """Parse a zone status response line.

    Format: usc,2,<zone>,<source>,<on/off>,<volume>,<mute>,<bass>,<treble>
    Example: usc,2,2,3,1,14,0,0,0
    """
    line = line.strip()
    if not line.startswith("usc,"):
        return None
    parts = line.split(",")
    # usc,1 is the unsolicited "ready" message after boot; usc,2 is a status reply.
    if len(parts) < 9 or parts[1] != "2":
        return None
    try:
        return ZoneStatus(
            zone=int(parts[2]),
            source=int(parts[3]),
            power=parts[4] == "1",
            volume=int(parts[5]),
            muted=parts[6] == "1",
            bass=int(parts[7]),
            treble=int(parts[8]),
        )
    except ValueError:
        return None


class NilesZR6Error(Exception):
    """Communication error with the ZR-6."""


class NilesZR6Client:
    """Asyncio client using short-lived TCP connections."""

    def __init__(self, host: str, port: int = 23, persistent: bool = False) -> None:
        self._host = host
        self._port = port
        self._lock = asyncio.Lock()
        self._persistent = persistent
        self._preader: asyncio.StreamReader | None = None
        self._pwriter: asyncio.StreamWriter | None = None
        self._dirty = False
        self.zone_settle = ZONE_SETTLE
        # Zone we last selected and confirmed; None when unknown (new
        # connection, or after a command that may have moved the selection).
        self._active_zone: int | None = None

    async def _acquire(self) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        """Return a connection: fresh per call (shared mode) or reused
        (persistent/exclusive mode, reconnecting when needed)."""
        if self._persistent:
            if self._dirty and self._pwriter is not None:
                await self._close(self._pwriter)
                self._pwriter = None
                self._preader = None
            if self._pwriter is None or self._pwriter.is_closing():
                self._preader, self._pwriter = await self._open()
                await self._flush_input(self._preader)
                self._dirty = False
                self._active_zone = None
            return self._preader, self._pwriter
        reader, writer = await self._open()
        await self._flush_input(reader)
        # Another controller may have used the bridge since our last session.
        self._active_zone = None
        return reader, writer

    async def _release(self, writer: asyncio.StreamWriter) -> None:
        """Close the connection (shared mode) or keep it open unless it is
        suspect (persistent mode)."""
        if not self._persistent:
            await self._close(writer)
            return
        if self._dirty or writer.is_closing():
            await self._close(writer)
            if writer is self._pwriter:
                self._pwriter = None
                self._preader = None

    def _mark_dirty(self) -> None:
        """Flag the persistent connection as suspect; it will be re-opened
        on the next operation."""
        self._dirty = True

    async def async_disconnect(self) -> None:
        """Close the persistent connection (used on unload)."""
        async with self._lock:
            if self._pwriter is not None:
                await self._close(self._pwriter)
                self._pwriter = None
                self._preader = None

    async def _open(self) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        try:
            return await asyncio.wait_for(
                asyncio.open_connection(self._host, self._port), CONNECT_TIMEOUT
            )
        except (OSError, asyncio.TimeoutError) as err:
            raise NilesZR6Error(
                f"Cannot connect to {self._host}:{self._port}: {err}"
            ) from err

    @staticmethod
    async def _close(writer: asyncio.StreamWriter) -> None:
        try:
            writer.close()
            await writer.wait_closed()
        except OSError:
            pass

    async def _send(self, writer: asyncio.StreamWriter, command: str) -> None:
        _LOGGER.debug("TX: %s", command)
        try:
            writer.write(command.encode("ascii") + TERMINATOR)
            await writer.drain()
        except OSError as err:
            self._mark_dirty()
            raise NilesZR6Error(f"Connection lost while sending: {err}") from err

    @staticmethod
    async def _read_line(reader: asyncio.StreamReader) -> str:
        # Responses are terminated with a carriage return.
        data = await asyncio.wait_for(reader.readuntil(b"\r"), READ_TIMEOUT)
        return data.decode("ascii", errors="ignore").strip()

    async def _read_until_prefix(
        self, reader: asyncio.StreamReader, prefixes: tuple[str, ...], max_lines: int = 10
    ) -> str:
        """Read lines until one starts with an expected prefix.

        Skips empty lines (leftover line feeds) and unrelated unsolicited
        messages. Returns \"\" on timeout/EOF.
        """
        for _ in range(max_lines):
            try:
                line = await self._read_line(reader)
            except (
                asyncio.TimeoutError,
                asyncio.IncompleteReadError,
                asyncio.LimitOverrunError,
                OSError,
            ):
                # A late reply could still arrive and be read as the answer to
                # the next command; never reuse a persistent connection then.
                self._mark_dirty()
                return ""
            if not line:
                continue
            _LOGGER.debug("RX: %s", line)
            if line.startswith(prefixes):
                return line
        return ""

    @staticmethod
    async def _flush_input(reader: asyncio.StreamReader) -> None:
        """Discard any stale buffered data (e.g. replies to another client's
        commands relayed by the RS232 bridge, or leftovers from a previous
        connection)."""
        for _ in range(10):
            try:
                data = await asyncio.wait_for(reader.read(1024), 0.15)
            except (asyncio.TimeoutError, OSError):
                return
            if not data:
                return

    async def _zsc(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter, zone: int, code: str
    ) -> None:
        """Send one zone specific command and validate its response."""
        await self._send(writer, f"zsc,{zone},{code}")
        # Whether a zone command moves the amp's active zone is undocumented;
        # treat the selection as unknown so the next status read settles.
        self._active_zone = None
        response = await self._read_until_prefix(reader, ("rzsc",))
        if "FAIL" in response:
            raise NilesZR6Error(f"Command zsc,{zone},{code} failed: {response}")

    async def _query_status(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        zone: int,
    ) -> ZoneStatus | None:
        """Ask the active zone for its status; None unless it is *zone*'s."""
        await self._send(writer, "znc,5")
        line = await self._read_until_prefix(reader, ("usc,2",))
        status = parse_usc(line)
        if status is None:
            _LOGGER.debug("Zone %s: no status reply", zone)
            return None
        if status.zone != zone:
            # Another controller (e.g. Node-RED) changed the active zone
            # between our select and query. Never attribute this reply.
            _LOGGER.debug(
                "Zone %s: discarding status reply for zone %s", zone, status.zone
            )
            self._active_zone = None
            return None
        return status

    async def _poll_zone(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        zone: int,
    ) -> ZoneStatus | None:
        """Select a zone, query its status, and validate the reply.

        After switching to another zone the amp needs a moment before its
        status reply describes the new zone (see ZONE_SETTLE); until then it
        answers with the new zone number but the previous zone's data. So
        after a switch we wait, then read twice and only accept a status the
        amp repeats. Returns None if no valid reply for *this* zone was
        received; the coordinator then keeps the last known status.
        """
        switched = self._active_zone != zone
        await self._send(writer, f"znc,4,{zone}")
        rznc = await self._read_until_prefix(reader, ("rznc,4,",))
        if rznc:
            parts = rznc.split(",")
            if len(parts) >= 3 and parts[2].strip() != str(zone):
                _LOGGER.debug(
                    "Zone %s: select confirmed a different zone (%s)", zone, rznc
                )
        if not switched:
            return await self._query_status(reader, writer, zone)
        self._active_zone = None
        if self.zone_settle:
            await asyncio.sleep(self.zone_settle)
        status = await self._query_status(reader, writer, zone)
        if status is None:
            return None
        confirm = await self._query_status(reader, writer, zone)
        if confirm != status:
            _LOGGER.debug(
                "Zone %s: status changed between reads (%s -> %s); reading again",
                zone,
                status,
                confirm,
            )
            if self.zone_settle:
                await asyncio.sleep(self.zone_settle)
            third = await self._query_status(reader, writer, zone)
            if third is None or third != confirm:
                _LOGGER.debug("Zone %s: no stable status this cycle", zone)
                return None
            status = third
        self._active_zone = zone
        return status

    async def _poll_zone_retry(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        zone: int,
    ) -> ZoneStatus | None:
        status = await self._poll_zone(reader, writer, zone)
        if status is None:
            status = await self._poll_zone(reader, writer, zone)
        return status

    async def async_get_status(self, zones: list[int]) -> dict[int, ZoneStatus]:
        """Poll status for the given zones over one short-lived connection.

        The ZR-6 only reports status for the active control zone, so for each
        zone we first make it active (znc,4,<zone>) and then request status
        (znc,5). Each reply is validated against the requested zone and
        retried once on mismatch, so interleaved commands from another
        controller can never corrupt zone states.
        """
        async with self._lock:
            reader, writer = await self._acquire()
            try:
                statuses: dict[int, ZoneStatus] = {}
                for zone in zones:
                    status = await self._poll_zone_retry(reader, writer, zone)
                    if status is not None:
                        statuses[zone] = status
                    else:
                        _LOGGER.debug("No valid status for zone %s this cycle", zone)
                if not statuses:
                    self._mark_dirty()
                    raise NilesZR6Error("No zone status received from ZR-6")
                return statuses
            finally:
                await self._release(writer)

    async def async_zone_command(
        self, zone: int, code: str, verify_zones: list[int] | None = None
    ) -> dict[int, ZoneStatus]:
        """Send a zone specific command and verify the result in one session.

        Sends zsc,<zone>,<code>, then re-reads zone status over the same
        connection so callers can update state immediately without a full
        poll cycle. By default only the commanded zone is verified; pass
        verify_zones to also verify others. Amps with the Zone Linking
        feature apply power/source commands to all linked zones at once, so
        callers sending those commands should verify all configured zones.

        Returns a dict of zone -> fresh status; zones whose verification
        read failed are omitted (the command itself was still sent).
        """
        zones = [zone] + [z for z in (verify_zones or []) if z != zone]
        async with self._lock:
            reader, writer = await self._acquire()
            try:
                await self._zsc(reader, writer, zone, code)
                statuses: dict[int, ZoneStatus] = {}
                for z in zones:
                    status = await self._poll_zone_retry(reader, writer, z)
                    if status is not None:
                        statuses[z] = status
                return statuses
            finally:
                await self._release(writer)

    async def async_set_volume(self, zone: int, target: int) -> ZoneStatus | None:
        """Emulate absolute volume using up/down steps with status feedback.

        The ZR-6 has no absolute volume command. This performs a closed loop
        over a single connection: read the current level, send a batch of
        up/down steps sized to the remaining difference, re-read, and correct.
        The measured per-step delta is used to size subsequent batches.
        """
        target = max(0, min(100, int(target)))
        async with self._lock:
            reader, writer = await self._acquire()
            try:
                status = await self._poll_zone_retry(reader, writer, zone)
                if status is None:
                    raise NilesZR6Error(f"Zone {zone}: no status; cannot set volume")
                step_size = 1  # measured on real hardware (1 point per step); refined after the first batch
                steps_sent = 0
                for _ in range(MAX_VOLUME_ROUNDS):
                    diff = target - status.volume
                    if abs(diff) <= 1:
                        break
                    code = CMD_VOL_UP if diff > 0 else CMD_VOL_DOWN
                    batch = max(1, min(abs(diff) // step_size, MAX_VOLUME_STEPS - steps_sent))
                    if batch <= 0:
                        break
                    before = status.volume
                    for _ in range(batch):
                        await self._zsc(reader, writer, zone, code)
                        steps_sent += 1
                    new_status = await self._poll_zone_retry(reader, writer, zone)
                    if new_status is None:
                        break
                    moved = abs(new_status.volume - before)
                    if moved == 0:
                        # At a limit, muted, or steps have no effect: stop.
                        status = new_status
                        break
                    step_size = max(1, round(moved / batch))
                    status = new_status
                    if steps_sent >= MAX_VOLUME_STEPS:
                        break
                return status
            finally:
                await self._release(writer)

    async def async_set_tone(self, zone: int, control: str, target: int) -> ZoneStatus | None:
        """Set bass or treble (-7..+7) using step commands with feedback.

        Steps one unit at a time and verifies movement via the zone status.
        Aborts if a step produces no change (protects against unsupported
        step codes on some firmware revisions).
        """
        if control not in ("bass", "treble"):
            raise ValueError(f"Unknown tone control: {control}")
        target = max(TONE_MIN, min(TONE_MAX, int(target)))
        up, down = (
            (CMD_BASS_UP, CMD_BASS_DOWN)
            if control == "bass"
            else (CMD_TREBLE_UP, CMD_TREBLE_DOWN)
        )
        async with self._lock:
            reader, writer = await self._acquire()
            try:
                status = await self._poll_zone_retry(reader, writer, zone)
                if status is None:
                    raise NilesZR6Error(f"Zone {zone}: no status; cannot set {control}")
                for _ in range(MAX_TONE_STEPS):
                    current = getattr(status, control)
                    diff = target - current
                    if diff == 0:
                        break
                    await self._zsc(reader, writer, zone, up if diff > 0 else down)
                    new_status = await self._poll_zone_retry(reader, writer, zone)
                    if new_status is None:
                        break
                    if getattr(new_status, control) == current:
                        _LOGGER.warning(
                            "Zone %s: %s step had no effect (value stuck at %s); "
                            "aborting tone adjustment",
                            zone,
                            control,
                            current,
                        )
                        status = new_status
                        break
                    status = new_status
                return status
            finally:
                await self._release(writer)

    async def async_global_command(self, code: str) -> None:
        """Send a global (party mode) command: znt,<code>,h.

        Per the protocol document the hold/global function only supports
        source selection (01-06, turns all party-enabled zones on) and OFF
        (10, turns all zones off).
        """
        async with self._lock:
            reader, writer = await self._acquire()
            try:
                await self._send(writer, f"znt,{code},h")
                self._active_zone = None
                response = await self._read_until_prefix(reader, ("rznt",))
                if "FAIL" in response:
                    raise NilesZR6Error(f"Command znt,{code},h failed: {response}")
            finally:
                await self._release(writer)

    async def async_tune(self, frequency: str) -> None:
        """Direct-tune the tuner: src,11,<frequency>.

        FM: 'XXX.X' (e.g. '102.7'); AM: 'XXXX' (e.g. '0560'). The tuner must
        be the selected source in the active zone.
        """
        async with self._lock:
            reader, writer = await self._acquire()
            try:
                await self._send(writer, f"src,11,{frequency}")
                response = await self._read_until_prefix(reader, ("rsrc",))
                if "FAIL" in response:
                    raise NilesZR6Error(f"Command src,11,{frequency} failed: {response}")
            finally:
                await self._release(writer)

    async def async_send_raw(self, command: str) -> list[str]:
        """Send a raw protocol command and return all response lines.

        Intended for diagnostics/advanced use via the niles_zr6.send_command
        service.
        """
        async with self._lock:
            reader, writer = await self._acquire()
            try:
                await self._send(writer, command)
                # A raw command can select another zone.
                self._active_zone = None
                lines: list[str] = []
                for _ in range(10):
                    try:
                        line = await self._read_line(reader)
                    except (
                        asyncio.TimeoutError,
                        asyncio.IncompleteReadError,
                        asyncio.LimitOverrunError,
                        OSError,
                    ):
                        break
                    if line:
                        _LOGGER.debug("RX: %s", line)
                        lines.append(line)
                return lines
            finally:
                await self._release(writer)
