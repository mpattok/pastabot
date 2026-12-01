# this should be a drop-in replacement for discord.FFmpegPCMAudio,
# with the added mix_in method seen below in the Mixer class

from collections.abc import Callable
from dataclasses import dataclass
import discord
import subprocess
import numpy as np
import threading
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
    def __init__(self, source: SourceData | None = None) -> None:
        self.sources: list[FFmpegStream] = []
        self.lock = threading.Lock()
        if source is not None:
            self.mix_in(source)
    # add a sound to the mixer

    def mix_in(self, source: SourceData) -> None:
        stream = FFmpegStream(source)
        time.sleep(1)
        with self.lock:
            self.sources.append(stream)
    # used by discord to get a frame

    def read(self) -> bytes:
        with self.lock:
            # play nothing if no sources (keeps stream alive)
            if not self.sources:
                return b'\x00' * FRAME_SIZE
            # get each frame's chunks and update live sources
            chunks: list[bytes] = []
            alive_sources: list[FFmpegStream] = []
            for s in self.sources:
                data = s.read()
                if data:
                    chunks.append(data)
                    alive_sources.append(s)
                else:
                    s.close()
            self.sources = alive_sources
        # no chunks = no live sources. play nothing as before
        if not chunks:
            return b'\x00' * FRAME_SIZE
        # get chunks that are the right size
        padded: list[bytes] = []
        for c in chunks:
            # ensure length = frame size
            if len(c) < FRAME_SIZE:
                c += b'\x00' * (FRAME_SIZE - len(c))  # pad
            padded.append(c)
        # combine the chunks
        mixed = np.zeros(FRAME_SIZE // 2, dtype=np.int32)
        for c in padded:
            mixed += np.frombuffer(c, dtype='<i2')
        return np.clip(mixed, -32768, 32767).astype('<i2').tobytes()
