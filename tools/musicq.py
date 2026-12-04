from collections.abc import Callable
from collections import deque
from dataclasses import dataclass
import discord

from .mixer import Mixer


class MusicQueue:
    @dataclass
    class Track:
        playing: Mixer.Stream
        waiting: deque[Mixer.Source]

    def __init__(self):
        self.tracks: dict[int, MusicQueue.Track] = {}
        self.mixer: Mixer | None = None

    def __str__(self) -> str:
        return f'MusicQueue(tracks={self.tracks}, mixer={self.mixer})'

    def __repr__(self) -> str:
        return f'MusicQueue{{tracks={self.tracks!r}, mixer={self.mixer!r}}}'

    def _enqueue(self, track: int, source: Mixer.Source) -> None:
        if self.mixer is None:
            self.mixer = Mixer()
        if track in self.tracks:
            self.tracks[track].waiting.append(source)
            return
        stream = self.mixer.mix_in(source)
        self.tracks[track] = MusicQueue.Track(stream, deque())

    def _dequeue(self, track: int) -> Mixer.Source:
        return self.tracks[track].waiting.popleft()

    def _cycle(self, vc: discord.VoiceClient | None, track: int, skip: bool = False) -> None:
        assert track in self.tracks and self.mixer is not None
        if skip:
            self.tracks[track].playing.close()
        elif self.tracks[track].playing.closed:
            if self.has_queue(track):
                stream = self.mixer.mix_in(self._dequeue(track))
                self.tracks[track].playing = stream
            else:
                del self.tracks[track]
        self.play(vc)

    def is_playing(self, track: int | None = None) -> bool:
        if track is None:
            return len(self.tracks) != 0
        return track in self.tracks

    def has_queue(self, track: int | None = None) -> bool:
        if track is None:
            return any(map(self.has_queue, self.tracks))
        return track in self.tracks and len(self.tracks[track].waiting) != 0

    def play(self, vc: discord.VoiceClient | None) -> None:
        if vc is None or self.mixer is None:
            return
        if vc.is_playing() and not self.is_playing():
            vc.stop()
            self.mixer = None
        elif not vc.is_playing() and self.is_playing() != 0:
            vc.play(self.mixer)

    def add(self, vc: discord.VoiceClient | None, track: int, path: str, after: Callable[[], object] | None = None, audio_filter: str = 'loudnorm') -> None:
        def _after():
            self._cycle(vc, track)
            if after:
                after()
        source = Mixer.Source(path, _after, audio_filter)
        self._enqueue(track, source)
        self._cycle(vc, track)

    def skip(self, vc: discord.VoiceClient | None = None, track: int | None = None) -> None:
        if track is not None:
            self._cycle(vc, track, skip=True)
            return
        for track in list(self.tracks):
            self.skip(vc, track)

    def clear(self, vc: discord.VoiceClient | None = None, track: int | None = None) -> None:
        while self.is_playing(track):
            self.skip(vc, track)
