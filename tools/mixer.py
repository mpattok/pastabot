# this should be a drop-in replacement for discord.FFmpegPCMAudio,
# with the added mix_in method seen below in the Mixer class

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import discord
import subprocess
import numpy as np
import time

# audio = 48K, 16-bit (2 bytes), dual channel
# frame = 20ms
FRAME_SIZE = int(48000 * 2 * 2 * 20/1000)

# utility classes for a stream

@dataclass(frozen=True)
class SourceData:
    path: str
    after: Callable[[], object] | None = None
    track: int | None = None
    audio_filter: str | None = None

class FFmpegStream:
    def __init__(self, source: SourceData) -> None:
        self.after = source.after
        self.track = source.track
        # get an ffmpeg stream of the source
        af = source.audio_filter if source.audio_filter is not None else "volume=1.5" if source.track == 1 else "loudnorm"
        cmd = ["ffmpeg", "-i", source.path,
               "-f", "s16le",  # signed 16-bit little-endian
               "-ar", "48000",  # bitrate
               "-ac", "2",  # dual channel
               "-filter:a", af,  # normalize
               "pipe:1"]  # send to pipe instead of file
        self.proc: subprocess.Popen[bytes] | None = subprocess.Popen(cmd,
                                                                     stdout=subprocess.PIPE,
                                                                     stderr=subprocess.DEVNULL
                                                                     )

    def read(self) -> bytes:
        # get frame of data (nothing if already closed)
        data = b'' if self.proc is None or self.proc.stdout is None else self.proc.stdout.read(
            FRAME_SIZE)
        # cleanup if we read nothing
        if not data and self.after is not None:
            self.after()
            self.after = None
        return data

    def close(self) -> None:
        # clean up the ffmpeg stream
        if self.proc:
            self.proc.kill()
            self.proc = None


class Mixer(discord.AudioSource):
    @dataclass(frozen=True)
    class Source:
        path: str
        after: Callable[[], object] | None = None
        audio_filter: str = 'loudnorm'
    class Stream:
        def __init__(self, source: Mixer.Source, warmup: float = 1.0):
            self.source: Mixer.Source = source
            cmd = [
                'ffmpeg', '-i', source.path,
                '-f', 's16le', '-ar', '48000', '-ac', '2',
                '-filter:a', source.audio_filter,
                'pipe:1'
            ]
            self.proc: subprocess.Popen[bytes] = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
            )
            self.start = time.time()
            self.warmup = warmup
            self.closed: bool = False
        def read(self) -> bytes:
            if time.time() - self.start < self.warmup: return b'\x00' * FRAME_SIZE
            data = b'' if self.closed or self.proc.stdout is None else self.proc.stdout.read(FRAME_SIZE)
            if not data: self.close()
            print(data)
            return data
        def close(self) -> None:
            if self.closed: return
            self.closed = True
            self.proc.kill()
            if self.source.after: self.source.after()
    def __init__(self, *sources: Mixer.Source) -> None:
        self.streams: list[Mixer.Stream] = []
        for source in sources:
            self.mix_in(source)
        self.all_output: bytes = b''

    # add a sound to the mixer

    def mix_in(self, source: Mixer.Source) -> Mixer.Stream:
        stream = Mixer.Stream(source)
        self.streams.append(stream)
        return stream
    # used by discord to get a frame

    def _read(self) -> bytes:
        # play nothing if no sources (keeps stream alive)
        if not self.streams:
            return b'\x00' * FRAME_SIZE
        # get each frame's chunks and update live sources
        chunks: list[bytes] = []
        alive_streams: list[Mixer.Stream] = []
        for stream in self.streams:
            data = stream.read()
            if data:
                chunks.append(data)
                alive_streams.append(stream)
        self.streams = alive_streams
        # no chunks = no live sources
        if not chunks: return b''
        # get chunks that are the right size
        padded: list[bytes] = []
        for chunk in chunks:
            # ensure length = frame size
            if len(chunk) < FRAME_SIZE:
                chunk += b'\x00' * (FRAME_SIZE - len(chunk))  # pad
            padded.append(chunk)
        # combine the chunks
        mixed = np.zeros(FRAME_SIZE // 2, dtype=np.int32)
        for chunk in padded:
            mixed += np.frombuffer(chunk, dtype='<i2')
        return np.clip(mixed, -32768, 32767).astype('<i2').tobytes()

    def read(self) -> bytes:
        data = self._read()
        self.all_output += data
        return data

    def dump(self, path: str) -> None:
        with open(path, 'wb') as f:
            f.write(self.all_output)